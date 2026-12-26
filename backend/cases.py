"""A running case: the plan, what residents answered, and what has happened so far."""
import os
import re
import secrets
import threading
from collections import Counter
from pathlib import Path
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field

from building import Building
from demo_case import START_DATE, new_case
from planner import NO_BED, Case, Move, check_plan, journeys, limit_with, make_plan, status

DATA = Path(__file__).parent / "data"


class Delay(BaseModel):
    type: Literal["delay"]
    job: str
    days: int = Field(ge=1, le=60)


class Refuse(BaseModel):
    type: Literal["refuse"]
    resident: str
    scope: Literal["this", "any"] = "this"


class Accept(BaseModel):
    type: Literal["accept"]
    resident: str


class AcceptAll(BaseModel):
    """Demo helper: every invented resident still being asked says yes."""
    type: Literal["accept_all"]


class Advance(BaseModel):
    type: Literal["advance"]
    to_day: int = Field(ge=1, le=1000)


class LoseBeds(BaseModel):
    """An outside building withdraws beds, from tonight."""
    type: Literal["lose_beds"]
    outside: str
    beds: int = Field(ge=1, le=500)


class UnsafeRoom(BaseModel):
    type: Literal["unsafe_room"]
    flat: str
    room: str


class Approve(BaseModel):
    """The owner agrees to the plan. Only then are residents asked."""
    type: Literal["approve"]


class Needs(BaseModel):
    """What a resident can manage. The planner never offers more than this."""
    type: Literal["needs"]
    resident: str
    max_rent: int | None = Field(None, ge=0, le=100_000)
    max_minutes: int | None = Field(None, ge=0, le=600)


class AskPerson(BaseModel):
    type: Literal["ask_person"]
    resident: str
    question: str = Field(min_length=1, max_length=500)


class Answered(BaseModel):
    type: Literal["answered"]
    resident: str


Event = Annotated[Union[Delay, Refuse, Accept, AcceptAll, Advance, LoseBeds, UnsafeRoom, Approve, Needs, AskPerson, Answered], Field(discriminator="type")]


class BadEvent(ValueError):
    pass


class Running(BaseModel):
    id: str
    version: int = 1
    case: Case
    past: dict[str, list[Move]] = {}  # moves that have happened
    log: list[dict] = []
    approved: bool = False
    questions: dict[str, str] = {}  # resident -> what they want a person to answer
    keys: dict[str, str] = {}  # resident -> the secret in their private link
    chats: dict[str, list[dict]] = {}  # resident -> full conversation, never shown to the owner


def _people(n: int) -> str:
    return "1 person" if n == 1 else f"{n} people"


def _place(run: Running, p: str) -> str:
    return next((o.name for o in run.case.outside if o.id == p), f"flat {p}")


def _offer(run: Running, i: str) -> str:
    moves = run.case.plan.moves.get(i, [])
    if not moves:
        return "stays where they are"
    x = moves[0]
    where = "another room in the same flat" if x.kind == "room" else _place(run, x.to)
    return f"is now offered {where}"


def _replan(run: Running) -> str:
    c, old = run.case, run.case.plan
    c.plan = make_plan(c)
    new = c.plan
    changed = [i for i in {*old.moves, *new.moves} if old.moves.get(i, []) != new.moves.get(i, [])]
    lost = sum(any(x not in new.moves.get(i, []) for x in xs) for i, xs in c.yes.items())
    # A yes covers one exact move. If the move changed, that person is asked again.
    c.yes = {i: kept for i, xs in c.yes.items() if (kept := [x for x in xs if x in new.moves.get(i, [])])}
    shift = new.finish - old.finish
    parts = [f"{_people(len(changed))} got a changed plan" if changed else "No one's moves changed"]
    if lost:
        parts.append(f"{_people(lost)} who had said yes must be asked again")
    if shift:
        parts.append(f"the finish is {abs(shift)} days {'later' if shift > 0 else 'earlier'}")
    # The owner's approval carries over unless the new plan is worse for them or for residents.
    score = lambda p: (p.nights_without_bed, p.no_bed_at_end, sum(p.still_over.values()), p.leaving, p.finish)
    if run.approved and any(n > o for n, o in zip(score(new), score(old))):
        run.approved = False
        parts.append("the owner must approve the new plan")
    return ", ".join(parts) + "."


def create(building: Building, option: str) -> Running:
    case = new_case(building, option)
    case.plan = make_plan(case)
    run = Running(id=secrets.token_urlsafe(9), case=case, keys={r.id: secrets.token_urlsafe(9) for r in case.residents})
    run.log.append({"day": 0, "text": "Plan made.", "result": ""})
    return run


def apply(old: Running, e: Event) -> Running:
    """Return the case after an event. The old one is untouched if anything fails."""
    run = old.model_copy(deep=True)
    c = run.case
    day, result = c.today, ""

    if isinstance(e, Delay):
        job = next((j for j in c.jobs if j.id == e.job), None)
        if not job:
            raise BadEvent("There is no such work")
        if status(job, c.today) == "done":
            raise BadEvent("That work has already finished")
        job.days += e.days
        if job.start is not None:
            job.end += e.days
        what = "living room" if job.kind == "living" else "bathroom"
        text = f"Flat {job.flat} {what} work will take {e.days} days longer."
        result = _replan(run)

    elif isinstance(e, Refuse):
        r = _resident(c, e.resident)
        moves = c.plan.moves.get(r.id, [])
        if not moves:
            raise BadEvent("This resident isn't being asked to move")
        x = moves[0]
        if e.scope == "any":
            r.refused.add("any")
            text = f"{r.id} refused to move at all."
        else:
            r.refused.add("room" if x.kind == "room" else x.to)
            text = f"{r.id} refused {'a change of room' if x.kind == 'room' else _place(run, x.to)}."
        c.yes.pop(r.id, None)
        result = _replan(run)
        result = f"{r.id} {_offer(run, r.id)}. {result}"

    elif isinstance(e, Accept):
        r = _resident(c, e.resident)
        if not c.plan.moves.get(r.id):
            raise BadEvent("This resident isn't being asked to move")
        if r.place != NO_BED:  # someone with no bed tonight never waits for the owner
            _need_approval(run)
        c.yes[r.id] = list(c.plan.moves[r.id])
        text = f"{r.id} said yes."

    elif isinstance(e, AcceptAll):
        _need_approval(run)
        n = sum(c.yes.get(i, []) != xs for i, xs in c.plan.moves.items())
        c.yes = {i: list(xs) for i, xs in c.plan.moves.items()}
        text = f"Demo: {_people(n)} said yes."

    elif isinstance(e, LoseBeds):
        o = next((o for o in c.outside if o.id == e.outside), None)
        if not o or e.beds > o.beds:
            raise BadEvent("That building doesn't have that many beds")
        o.beds -= e.beds
        there = [r for r in c.residents if r.place == o.id]
        # If people must get up tonight, start with those who were leaving soonest anyway.
        there.sort(key=lambda r: (c.plan.moves[r.id][0].day if c.plan.moves.get(r.id) else 10**6, r.id))
        out = there[: max(0, len(there) - o.beds)]
        for r in out:
            r.place, r.room = NO_BED, None
        text = f"{o.name} withdrew {e.beds} {'bed' if e.beds == 1 else 'beds'}."
        result = (f"{_people(len(out))} lost their bed tonight. " if out else "") + _replan(run)

    elif isinstance(e, UnsafeRoom):
        flat = next((f for f in c.building.flats if f.id == e.flat), None)
        room = next((x for x in flat.rooms if x.id == e.room), None) if flat else None
        if not room or room.closed:
            raise BadEvent("There is no such open room")
        for j in [j for j in c.jobs if j.flat == flat.id and j.kind == "living" and room.kind == "living"]:
            if status(j, c.today) == "running":
                raise BadEvent("That room is already closed for works")
            if status(j, c.today) == "waiting":
                c.jobs.remove(j)
        room.closed = True
        out = [r for r in c.residents if r.place == flat.id and r.room == room.id]
        for r in out:
            r.place, r.room = NO_BED, None
        text = f"{room.name} in flat {flat.id} was closed as unsafe."
        result = f"{_people(len(out))} must leave it tonight. {_replan(run)}"

    elif isinstance(e, Approve):
        run.approved = True
        text = "The owner approved the plan. Residents can now answer."

    elif isinstance(e, Needs):
        r = _resident(c, e.resident)
        r.max_rent = e.max_rent if e.max_rent is not None else r.max_rent
        r.max_minutes = e.max_minutes if e.max_minutes is not None else r.max_minutes
        text = f"{r.id} updated what they can manage."
        outs = {o.id: o for o in c.outside}
        if any(x.to in outs and not r.accepts(outs[x.to]) for x in c.plan.moves.get(r.id, [])):
            c.yes.pop(r.id, None)
            result = _replan(run)
            result = f"{r.id} {_offer(run, r.id)}. {result}"

    elif isinstance(e, AskPerson):
        run.questions[_resident(c, e.resident).id] = e.question
        text = f"{e.resident} asked to speak to a person."

    elif isinstance(e, Answered):
        if run.questions.pop(e.resident, None) is None:
            raise BadEvent("There is no open question from this resident")
        text = f"A person answered {e.resident}."

    else:
        _need_approval(run)
        if e.to_day <= c.today:
            raise BadEvent("Time only goes forward")
        unanswered = [x.day for i, xs in c.plan.moves.items() for x in xs if x not in c.yes.get(i, [])]
        stop = min([e.to_day, *unanswered])
        if stop <= c.today:
            raise BadEvent("Someone due to move today hasn't said yes. Record their answer first")
        _advance(run, stop)
        day = stop
        text = "Time moved forward."
        if stop < e.to_day:
            result = "Stopped here because someone due to move hasn't said yes."

    check_plan(c, c.plan, new=False)  # a new plan was already checked in full
    run.version += 1
    run.log.append({"day": day, "text": text, "result": result})
    return run


def _need_approval(run: Running) -> None:
    if not run.approved:
        raise BadEvent("The owner must approve the plan first")


def _resident(c: Case, i: str):
    r = next((r for r in c.residents if r.id == i), None)
    if not r:
        raise BadEvent("There is no such resident")
    return r


def _advance(run: Running, day: int) -> None:
    """Carry out everything before `day`. Every move here already has a yes."""
    c = run.case
    for r in c.residents:
        todo = c.plan.moves.get(r.id, [])
        if r.place == NO_BED:
            c.nights_past += min([day, *(x.day for x in todo[:1])]) - c.today
        for x in [x for x in todo if x.day < day]:
            r.place, r.room = x.to, x.room
            run.past.setdefault(r.id, []).append(x)
        c.plan.moves[r.id] = [x for x in todo if x.day >= day]
        c.yes[r.id] = [x for x in c.yes.get(r.id, []) if x.day >= day]
    c.plan.moves = {i: xs for i, xs in c.plan.moves.items() if xs}
    c.yes = {i: xs for i, xs in c.yes.items() if xs}
    for j in c.plan.jobs:
        if j.start is not None and j.start < day:
            real = next(k for k in c.jobs if k.id == j.id)
            real.start, real.end = j.start, j.end
    c.today = day


def view(run: Running) -> dict:
    """What the screen shows."""
    c, p = run.case, run.case.plan
    people = {r.id: r for r in c.residents}
    outs = {o.id for o in c.outside}
    final = {i: (journeys(p.moves.get(i, [])) or [None])[-1] for i in people}
    ends = Counter(c.flat_group[f] for f, n in p.still_over.items() for _ in range(n))
    peak = {}
    for o in c.outside:
        days = range(c.today, p.finish + 1)
        peak[o.id] = [sum(_where(people[i], p.moves.get(i, []), t) == o.id for i in people) for t in days]
    return {
        "id": run.id, "version": run.version, "option": c.option, "start_date": START_DATE,
        "today": c.today, "target_day": c.target_day, "finish": p.finish, "late_days": p.late_days,
        "people": len(people), "leaving": sum((m.to if m else people[i].place) in outs for i, m in final.items()),
        "nights_without_bed": c.nights_past + p.nights_without_bed, "no_bed_at_end": p.no_bed_at_end,
        "no_bed_now": sum(r.place == NO_BED for r in c.residents), "approved": run.approved, "questions": run.questions,
        "best_possible": p.best_possible,
        "beds_needed": dict(ends), "still_over": p.still_over,
        "jobs": [{**j.model_dump(), "status": "blocked" if j.start is None else status(j, c.today)} for j in p.jobs],
        "outside": [{**o.model_dump(), "used": peak[o.id]} for o in c.outside],
        "flats": [{"id": f.id, "floor": f.floor, "group": c.flat_group[f.id], "people": sum(r.place == f.id for r in c.residents),
                   "rooms": [{"id": x.id, "name": x.name, "closed": x.closed} for x in f.rooms]} for f in c.building.flats],
        "residents": [{
            "id": i, "key": run.keys[i], "home": r.home, "place": r.place, "rent": r.rent, "minutes": r.minutes,
            "moves": [x.model_dump() for x in p.moves.get(i, [])],
            "past": [x.model_dump() for x in run.past.get(i, [])],
            "answered": all(x in c.yes.get(i, []) for x in p.moves.get(i, [])),
        } for i, r in people.items() if p.moves.get(i) or run.past.get(i) or r.place == NO_BED],
        "log": run.log[::-1],
    }


def _where(r, moves, day):
    here = r.place
    for x in moves:
        if x.day <= day:
            here = x.to
    return here


def resident_view(run: Running, i: str) -> dict:
    """Only this resident's own facts. Nothing about anyone else."""
    c = run.case
    r = _resident(c, i)
    moves = c.plan.moves.get(i, []) if run.approved or r.place == NO_BED else []
    name = lambda p: "no bed" if p == NO_BED else _place(run, p)
    outs = {o.id: o for o in c.outside}
    return {
        "id": i, "start_date": START_DATE, "today": c.today, "rent": r.rent, "minutes": r.minutes["home"],
        "place": name(r.place), "answered": all(x in c.yes.get(i, []) for x in moves), "waiting_for_person": i in run.questions,
        "max_rent": r.max_rent, "max_minutes": r.max_minutes,
        "moves": [{
            "day": x.day, "kind": x.kind, "to": name(x.to),
            "until": next((y.day for y in moves if y.day > x.day and y.kind != "room"), None) if x.kind == "temporary" else None,
            "rent": outs[x.to].rent if x.to in outs else r.rent,
            "minutes": r.minutes[x.to] if x.to in outs else r.minutes["home"],
        } for x in moves],
        "chat": [m for m in map(_spoken, run.chats.get(i, [])) if m],
    }


def _spoken(m: dict) -> dict | None:
    """The readable part of a stored message, without tool calls or thinking."""
    text = m["content"] if isinstance(m["content"], str) else "\n".join(b["text"] for b in m["content"] if b["type"] == "text")
    return {"who": m["role"], "text": text} if text.strip() else None


def engineer_view(run: Running) -> dict:
    """Room data and works for the engineering office. No resident is named."""
    c = run.case
    flats = []
    for f in c.building.flats:
        jobs = [j for j in c.plan.jobs if j.flat == f.id]
        done = [j for j in jobs if j.start is not None]
        flats.append({
            **f.model_dump(), "people_now": sum(r.place == f.id for r in c.residents),
            "limit_now": limit_with(f, False, 0),
            "limit_after": limit_with(f, any(j.kind == "living" for j in done), sum(j.kind == "bath" for j in done)),
            "jobs": [j.model_dump() for j in jobs],
        })
    return {"id": run.id, "start_date": START_DATE, "crews": c.crews, "approved": run.approved, "flats": flats,
            "limit_after": sum(f["limit_after"] for f in flats)}


class Store:
    """Each case is one file in `data`, so a restart loses nothing."""

    def __init__(self, folder: Path = DATA):
        self.folder = folder
        self.runs: dict[str, Running] = {}
        self.lock = threading.RLock()  # one plan at a time: the solver uses every core

    def _save(self, run: Running) -> Running:
        self.folder.mkdir(exist_ok=True)
        temp = self.folder / f"{run.id}.tmp"
        temp.write_text(run.model_dump_json(), encoding="utf-8")
        os.replace(temp, self.folder / f"{run.id}.json")
        self.runs[run.id] = run
        return run

    def get(self, case_id: str) -> Running:
        if case_id not in self.runs:
            path = self.folder / f"{case_id}.json"
            if not re.fullmatch(r"[\w-]{1,40}", case_id) or not path.exists():
                raise KeyError(case_id)
            self.runs[case_id] = Running.model_validate_json(path.read_text(encoding="utf-8"))
        return self.runs[case_id]

    def new(self, building: Building, option: str) -> Running:
        with self.lock:
            return self._save(create(building, option))

    def event(self, case_id: str, version: int | None, e: Event) -> Running | None:
        """`version` guards against repeats. None means act on whatever is current."""
        with self.lock:
            run = self.get(case_id)
            if version is not None and run.version != version:
                return None  # a repeat, or someone else changed the case first
            return self._save(apply(run, e))

    def by_link(self, link: str) -> tuple[Running, str]:
        """A resident's private link is `<case>.<key>`."""
        case_id, _, key = link.partition(".")
        run = self.get(case_id)
        for i, k in run.keys.items():
            if secrets.compare_digest(k.encode(), key.encode()):
                return run, i
        raise KeyError(link)

    def save_chat(self, case_id: str, resident: str, messages: list[dict]) -> None:
        with self.lock:
            run = self.get(case_id).model_copy(deep=True)
            run.chats[resident] = messages
            self._save(run)
