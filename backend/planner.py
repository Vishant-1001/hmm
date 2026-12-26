"""Schedules building works and residents' moves together.

`make_plan` proposes a plan with OR-Tools CP-SAT. `check_plan` then replays it night by
night with separate, simpler code. A plan that fails the replay is never shown.

Days are whole numbers from the start date. A move on day 5 means the first night in the
new bed is night 5. Work from day 5 to day 15 occupies nights 5 to 14.
"""
import os
from collections import Counter
from typing import Literal

from ortools.sat.python import cp_model
from pydantic import BaseModel

from building import Building, Flat, evaluate_flat, OPTIONS
from capacity import flat_capacity

WORKERS = min(16, os.cpu_count() or 8)
GAP = 0.002  # stop once no plan can score more than 0.2% better
TRACE = False
NO_BED = "none"  # the place of someone who has just lost their bed
NOTICE_DAYS = 3  # our choice: nobody is asked to move sooner than this


class PlanError(RuntimeError):
    pass


class Resident(BaseModel):
    id: str
    group: Literal["men", "women"]
    home: str  # flat they lived in on day 0
    place: str  # flat or outside building they sleep in now, or NO_BED
    room: str | None
    rent: int
    minutes: dict[str, int]  # trip to work from "home" and from each outside building
    refused: set[str] = set()  # places, "room" (a change of room) or "any"
    max_rent: int | None = None
    max_minutes: int | None = None  # longest trip to work

    def accepts(self, o: "Outside") -> bool:
        """What they told us they can manage."""
        return (self.max_rent is None or o.rent <= self.max_rent) and (self.max_minutes is None or self.minutes[o.id] <= self.max_minutes)


class Outside(BaseModel):
    id: str
    name: str
    group: Literal["men", "women"]
    beds: int
    from_day: int
    rent: int
    permit: str
    permit_checked: bool


class Job(BaseModel):
    id: str
    flat: str
    kind: Literal["living", "bath"]
    days: int
    start: int | None = None
    end: int | None = None


class Move(BaseModel):
    day: int
    kind: Literal["leave", "temporary", "return", "other_flat", "room"]
    to: str
    room: str | None = None


class Plan(BaseModel):
    jobs: list[Job]  # start is None when the work can't go ahead
    moves: dict[str, list[Move]]
    finish: int
    late_days: int
    leaving: int
    still_over: dict[str, int]  # flat -> people above its limit at the end
    nights_without_bed: int = 0  # from today to the end of the plan
    no_bed_at_end: int = 0
    best_possible: bool  # proved: no plan can score more than GAP better


class Case(BaseModel):
    building: Building
    option: str
    flat_group: dict[str, Literal["men", "women"]]
    residents: list[Resident]
    outside: list[Outside]
    jobs: list[Job]
    crews: int = 2
    target_day: int
    today: int = 0
    nights_past: int = 0  # nights without a bed that have already happened
    plan: Plan | None = None
    yes: dict[str, list[Move]] = {}  # the exact moves each resident agreed to


# ---------- facts about a flat, shared by the solver and the checker ----------

def status(job: Job, today: int) -> str:
    if job.start is None or job.start >= today:
        return "waiting"
    return "done" if job.end <= today else "running"


def limit_with(flat: Flat, living: bool, baths: int) -> int:
    areas = [r.area_m2 for r in flat.rooms if not r.closed and (living or r.kind == "bedroom")]
    return flat_capacity(areas, flat.kitchen_m2, flat.full_baths + baths, flat.toilets, flat.showers)[0]


def beds_in_open_rooms(flat: Flat) -> dict[str, int]:
    """While the living room is closed: never more people in a bedroom than on day 0,
    unless its legal number is higher."""
    return {r.id: max(r.people, r.places(False)) for r in flat.rooms if r.kind == "bedroom" and not r.closed}


def option_jobs(building: Building, option: str, days: dict[str, int]) -> list[Job]:
    _, _, living, bath = next(o for o in OPTIONS if o[0] == option)
    jobs = []
    for f in building.flats:
        r = evaluate_flat(f, living, bath)
        if r["added_baths"]:
            jobs.append(Job(id=f"{f.id}-bath", flat=f.id, kind="bath", days=days["bath"]))
        if r["uses_living"]:
            jobs.append(Job(id=f"{f.id}-living", flat=f.id, kind="living", days=days["living"]))
    return jobs


def journeys(moves: list[Move]) -> list[Move]:
    return [m for m in moves if m.kind != "room"]


# ---------- the solver ----------

def make_plan(case: Case, seconds: float = 12) -> Plan:
    T = case.today
    waiting = [j for j in case.jobs if status(j, T) == "waiting"]
    active = [j for j in case.jobs if status(j, T) != "waiting"]
    H = max([case.target_day, T] + [j.end for j in active]) + sum(j.days for j in waiting) + 40
    flats = {f.id: f for f in case.building.flats}
    outs = {o.id: o for o in case.outside if o.permit_checked}
    before = {r.id: journeys(case.plan.moves.get(r.id, [])) if case.plan else None for r in case.residents}
    before = {k: v and [m for m in v if m.day >= T] for k, v in before.items()}

    m = cp_model.CpModel()
    finish = m.new_int_var(T, H, "finish")

    # Works
    go, start, crew, settle, limit, over, target = {}, {}, [], {}, {}, {}, {}
    for fid, f in flats.items():
        mine = [j for j in waiting if j.flat == fid]
        fixed = [j for j in active if j.flat == fid]
        go[fid] = m.new_bool_var(f"go{fid}")
        if not mine:
            m.add(go[fid] == 1)
        settle[fid] = m.new_int_var(T, H, f"settle{fid}")
        spans = []
        for j in fixed:
            spans.append(m.new_fixed_size_interval_var(j.start, j.days, j.id))
            m.add(settle[fid] >= j.end)
            m.add(finish >= j.end)
        for j in mine:
            s = start[j.id] = m.new_int_var(T, H - j.days, j.id)
            spans.append(m.new_optional_fixed_size_interval_var(s, j.days, go[fid], j.id))
            m.add(settle[fid] >= s + j.days).only_enforce_if(go[fid])
            m.add(finish >= s + j.days).only_enforce_if(go[fid])
            m.add(s == T).only_enforce_if(~go[fid])
        m.add_no_overlap(spans)
        crew += spans
        has = lambda js, k: sum(j.kind == k for j in js)
        low = limit_with(f, has(fixed, "living") > 0, has(fixed, "bath"))
        target[fid] = limit_with(f, has(fixed + mine, "living") > 0, has(fixed + mine, "bath"))
        limit[fid] = low + (target[fid] - low) * go[fid]
        over[fid] = m.new_int_var(0, len(case.residents), f"over{fid}")
    m.add_cumulative(crew, [1] * len(crew), case.crews)

    # Flats that will have room for someone from another flat
    promised = Counter(r.place for r in case.residents)
    promised.update(r.home for r in case.residents if r.place in outs and before[r.id] and before[r.id][-1].to == r.home)
    hosts = {fid for fid in flats if promised[fid] < target[fid]}

    stay, mid, fin, a, b = {}, {}, {}, {}, {}
    beds_used = {p: [] for p in [*outs, *hosts]}
    arrivals, leavers = {fid: [] for fid in flats}, {fid: [] for fid in flats}
    cost, changed, nights = [], [], []
    for r in case.residents:
        i = r.id
        stay[i], a[i], b[i] = m.new_bool_var(f"stay{i}"), m.new_int_var(T, H + 1, f"a{i}"), m.new_int_var(T, H + 1, f"b{i}")
        ok = lambda p: "any" not in r.refused and p not in r.refused
        others = [p for p, o in outs.items() if o.group == r.group and ok(p) and (r.accepts(o) or p == r.place)]
        others += [p for p in hosts if case.flat_group[p] == r.group and ok(p)]
        mid[i] = {p: m.new_bool_var(f"mid{i}{p}") for p in others if p != r.place}
        ends = {*others, r.home} if ok(r.home) else set(others)
        fin[i] = {p: m.new_bool_var(f"fin{i}{p}") for p in sorted(ends)}
        m.add_exactly_one([stay[i], *fin[i].values()])
        via = m.new_bool_var(f"via{i}")
        m.add(sum(mid[i].values()) == via)
        m.add_implication(via, ~stay[i])
        if r.place in fin[i]:  # ending where you are now means going away and coming back
            m.add_implication(fin[i][r.place], via)
        for p in mid[i].keys() & fin[i].keys():
            m.add_at_most_one(mid[i][p], fin[i][p])
        m.add(a[i] == H + 1).only_enforce_if(stay[i])  # so their bed is never free
        m.add(b[i] <= H).only_enforce_if(~stay[i])
        m.add(b[i] == a[i]).only_enforce_if(~via)
        m.add(b[i] > a[i]).only_enforce_if(via)
        trip = m.new_int_var(0, H - T, f"trip{i}")
        m.add(a[i] + trip == b[i])
        m.add(finish >= b[i]).only_enforce_if(~stay[i])

        # Fair notice, unless they already agreed to exactly this move
        agreed = [x for x in journeys(case.yes.get(i, [])) if x.day >= T]
        keep = m.new_bool_var(f"keep{i}")
        bed = None
        if agreed:
            bed = (mid if agreed[0].kind == "temporary" else fin)[i].get(agreed[0].to)
        if bed is None:
            m.add(keep == 0)
        else:
            m.add(a[i] == agreed[0].day).only_enforce_if(keep)
            m.add_implication(keep, bed)
            m.add(via == (agreed[0].kind == "temporary")).only_enforce_if(keep)
        if r.place == NO_BED:  # an emergency, so a bed can be offered tonight
            nights.append(a[i] - T)
        else:
            m.add(a[i] >= min(T + NOTICE_DAYS, H)).only_enforce_if(~keep)

        if r.place in beds_used:
            beds_used[r.place].append(m.new_interval_var(T, a[i] - T, a[i], f"now{i}"))
        for p, v in mid[i].items():
            beds_used[p].append(m.new_optional_interval_var(a[i], trip, b[i], v, f"m{i}{p}"))
            if p in flats:
                m.add(a[i] >= settle[p]).only_enforce_if(v)
                m.add(over[p] == 0).only_enforce_if(v)
        for p, v in fin[i].items():
            if p in beds_used:
                beds_used[p].append(m.new_optional_interval_var(b[i], H + 1 - b[i], H + 1, v, f"f{i}{p}"))
            if p in flats:  # nobody moves into a flat that is above its limit
                if p != r.place:  # someone who goes away and returns is already counted
                    arrivals[p].append(v)
                m.add(b[i] >= settle[p]).only_enforce_if(v)
                m.add(over[p] == 0).only_enforce_if(v)
        if r.place in flats:
            gone = 1 - stay[i] - fin[i].get(r.place, 0)
            leavers[r.place].append(gone)
            for p, v in fin[i].items():
                if p != r.place:
                    m.add(a[i] <= settle[r.place]).only_enforce_if(v)

        # Smaller goals: rent, travel, time away, and keeping earlier plans
        for p in others:
            if p in outs:
                worse = max(0, r.minutes[p] - r.minutes["home"]) + max(0, outs[p].rent - r.rent) // 10
                cost.append(worse * fin[i][p])
                if p in mid[i]:
                    cost.append(worse // 4 * mid[i][p])
        cost.append(1000 * (1 - stay[i]) + 1000 * via + trip)
        if before[i] is not None:
            same = m.new_bool_var(f"same{i}")
            old = before[i]
            if not old:
                m.add(stay[i] == 1).only_enforce_if(same)
            else:
                want = [(fin[i], old[-1].to, b[i], old[-1].day)]
                want += [(mid[i], old[0].to, a[i], old[0].day)] if len(old) == 2 else []
                m.add(via == (len(old) == 2)).only_enforce_if(same)
                for group, place, day, old_day in want:
                    m.add(group[place] == 1).only_enforce_if(same) if place in group else m.add(same == 0)
                    m.add(day == old_day).only_enforce_if(same)
            agreed_all = bool(old) and all(x in case.yes.get(i, []) for x in old)
            changed.append((3000 if agreed_all else 300) * (1 - same))

    for fid, f in flats.items():
        here = [r for r in case.residents if r.place == fid]
        m.add(len(here) - sum(leavers[fid]) + sum(arrivals[fid]) <= limit[fid] + over[fid])
        closing = next((j for j in waiting if j.flat == fid and j.kind == "living"), None)
        if closing:
            living = {x.id for x in f.rooms if x.kind == "living"}
            away = {}
            for r in here:
                v = away[r.id] = m.new_bool_var(f"away{r.id}")
                m.add_implication(v, ~stay[r.id])
                m.add(a[r.id] <= start[closing.id]).only_enforce_if(v)
                if r.room in living and r.refused & {"room", "any"}:
                    m.add_implication(go[fid], v)  # no work in a room someone won't leave
            m.add(sum(away.values()) >= len(here) - sum(beds_in_open_rooms(f).values())).only_enforce_if(go[fid])
        opened = any(j.flat == fid and j.kind == "living" for j in active)
        for x in f.rooms:
            fixed_people = [stay[r.id] for r in here if r.room == x.id and r.refused & {"room", "any"}]
            if fixed_people:
                n = x.places(opened)
                if closing and x.kind == "living":
                    n = x.places(True) * go[fid]
                m.add(sum(fixed_people) <= n + over[fid])
        if fid in hosts:
            room_for = m.new_int_var(0, target[fid] + len(case.residents), f"room{fid}")
            m.add(room_for == limit[fid] + over[fid])
            m.add_cumulative(beds_used[fid], [1] * len(beds_used[fid]), room_for)
    for p, o in outs.items():
        spans, needs = list(beds_used[p]), [1] * len(beds_used[p])
        if o.from_day > T:  # not open yet
            spans.append(m.new_fixed_size_interval_var(T, o.from_day - T, f"shut{p}"))
            needs.append(o.beds)
        m.add_cumulative(spans, needs, o.beds)

    leaving = sum(v for i in fin for p, v in fin[i].items() if p in outs)
    leaving += sum(stay[r.id] for r in case.residents if r.place in outs)
    late = m.new_int_var(0, H, "late")
    m.add(late >= finish - case.target_day)
    first = sum(nights) * 10000 + sum(over.values()) * 1000 + late

    # Starting suggestion: the old plan if there is one, else do all works and move only who must go.
    for fid in go:
        m.add_hint(go[fid], 1)
        m.add_hint(over[fid], 0)
    old_starts = {j.id: j.start for j in case.plan.jobs} if case.plan else {}
    for k, v in start.items():
        if old_starts.get(k) is not None and old_starts[k] >= T:
            m.add_hint(v, old_starts[k])
    for fid in flats:
        here = [r for r in case.residents if r.place == fid]
        spare = len(here) - target[fid]
        for r in sorted(here, key=lambda r: min((r.minutes[p] for p in outs if p in fin[r.id]), default=999)):
            if before[r.id] is None:
                m.add_hint(stay[r.id], spare <= 0)
                spare -= 1
            else:
                m.add_hint(stay[r.id], not before[r.id])

    def run(goal, limit_s, hint=None):
        m.minimize(goal)
        if hint:
            m.clear_hints()
            for k in range(len(m.proto.variables)):
                v = m.get_int_var_from_proto_index(k)
                m.add_hint(v, hint.value(v))
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = limit_s
        s.parameters.num_workers = WORKERS
        s.parameters.random_seed = 1
        s.parameters.relative_gap_limit = GAP
        return s, s.solve(m)

    # First: a bed every night, everyone within the limits, on time. Then everything else, without losing that.
    s1, st = run(first, seconds / 3)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise PlanError(f"solver said {s1.status_name(st)}")
    proved = st == cp_model.OPTIMAL
    if TRACE:
        print("stage 1", s1.status_name(st), s1.objective_value, s1.best_objective_bound, round(s1.wall_time, 1))
    m.add(first <= int(s1.objective_value))
    works = sum(start.values()) if start else 0
    s, st = run(10000 * leaving + sum(changed) + sum(cost) + 5 * finish + works, seconds * 2 / 3, s1)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        s, st = s1, cp_model.FEASIBLE
    if TRACE:
        print("stage 2", s.status_name(st), s.objective_value, s.best_objective_bound, round(s.wall_time, 1))
    proved = proved and st == cp_model.OPTIMAL

    # Read the answer
    jobs = [j.model_copy() for j in active]
    for j in waiting:
        t = s.value(start[j.id]) if s.value(go[j.flat]) else None
        jobs.append(j.model_copy(update={"start": t, "end": None if t is None else t + j.days}))
    moves: dict[str, list[Move]] = {r.id: [] for r in case.residents}
    for r in case.residents:
        i = r.id
        if s.value(stay[i]):
            continue
        end = next(p for p, v in fin[i].items() if s.value(v))
        via = next((p for p, v in mid[i].items() if s.value(v)), None)
        if via:
            moves[i].append(Move(day=s.value(a[i]), kind="temporary", to=via))
        kind = "leave" if end in outs else "return" if end == r.home else "other_flat"
        moves[i].append(Move(day=s.value(b[i]), kind=kind, to=end))
    still_over = {fid: s.value(v) for fid, v in over.items() if s.value(v)}
    for f in flats.values():
        choose_rooms(case, f, jobs, moves)
    last = [T] + [j.end for j in jobs if j.end] + [x.day for ms in moves.values() for x in ms]
    end_place = {r.id: (journeys(moves[r.id]) or [Move(day=0, kind="leave", to=r.place)])[-1].to for r in case.residents}
    plan = Plan(
        jobs=sorted(jobs, key=lambda j: (j.flat, j.kind)), moves={k: v for k, v in moves.items() if v},
        finish=max(last), late_days=max(0, max(last) - case.target_day),
        no_bed_at_end=sum(p == NO_BED for p in end_place.values()),
        leaving=sum(p in outs for p in end_place.values()), still_over=still_over, best_possible=proved,
    )
    plan.nights_without_bed = check_plan(case, plan)
    return plan


def choose_rooms(case: Case, flat: Flat, jobs: list[Job], moves: dict[str, list[Move]]) -> None:
    """Pick rooms once the solver has decided who is in the flat, with few room changes."""
    T, mine = case.today, [j for j in jobs if j.flat == flat.id and j.start is not None]
    here = [r for r in case.residents if r.place == flat.id]
    out_day = {r.id: journeys(moves[r.id])[0].day for r in here if journeys(moves[r.id])}
    stuck = lambda r: bool(r.refused & {"room", "any"})
    room = {r.id: r.room for r in here}
    work = next((j for j in mine if j.kind == "living"), None)
    living = {x.id for x in flat.rooms if x.kind == "living"}

    if work and work.start >= T:
        inside = [r for r in here if out_day.get(r.id, work.start + 1) > work.start]
        space = beds_in_open_rooms(flat)
        used = Counter(room[r.id] for r in inside if room[r.id] not in living)
        for r in inside:
            if room[r.id] in living:
                room[r.id] = max(space, key=lambda x: space[x] - used[x])
                used[room[r.id]] += 1
                moves[r.id].append(Move(day=work.start, kind="room", to=flat.id, room=room[r.id]))

    settle = max([T] + [j.end for j in mine] + [out_day[r.id] for r in here if journeys(moves[r.id])[-1:] and journeys(moves[r.id])[-1].to != flat.id])
    places = {x.id: x.places(bool(work)) for x in flat.rooms}
    cap = limit_with(flat, bool(work), sum(j.kind == "bath" for j in mine))
    used, homeless_room = Counter(), []
    for r in sorted((r for r in here if r.id not in out_day), key=lambda r: (not stuck(r), r.id)):
        if used[room[r.id]] < places[room[r.id]] and used.total() < cap:
            used[room[r.id]] += 1
        else:
            homeless_room.append(r)
    for r in homeless_room:
        free = [x for x in places if used[x] < places[x]]
        if free and used.total() < cap and not stuck(r):
            pick = max(free, key=lambda x: places[x] - used[x])
            used[pick] += 1
            moves[r.id].append(Move(day=settle, kind="room", to=flat.id, room=pick))

    # People arriving: a room with a free place for their whole stay
    stays = []
    for r in case.residents:
        trips = journeys(moves[r.id])
        for k, x in enumerate(trips):
            if x.to == flat.id:
                stays.append((x.day, trips[k + 1].day if k + 1 < len(trips) else 10**6, r, x))
    given = []
    for s, e, r, x in sorted(stays, key=lambda q: (q[0], q[2].id)):
        taken = used + Counter(g for gs, ge, g in given if gs < e and s < ge)
        free = [p for p in places if taken[p] < places[p]]
        x.room = r.room if r.home == flat.id and r.room in free else max(free or places, key=lambda p: places[p] - taken[p])
        given.append((s, e, x.room))
    for r in case.residents:
        moves[r.id].sort(key=lambda x: x.day)


# ---------- the independent check ----------

def check_plan(case: Case, plan: Plan, new: bool = True) -> int:
    """Replay every night. Raises PlanError on a broken rule, else returns nights without a bed.

    `new` checks notice too. Notice counts from when a move is planned, not from today.
    """
    def need(ok, why):
        if not ok:
            raise PlanError(why)

    T, flats = case.today, {f.id: f for f in case.building.flats}
    outs = {o.id: o for o in case.outside}
    people = {r.id: r for r in case.residents}
    place = {r.id: r.place for r in case.residents}
    room = {r.id: r.room for r in case.residents}
    jobs = [j for j in plan.jobs if j.start is not None]
    by_day: dict[int, list] = {}
    for i, ms in plan.moves.items():
        for x in ms:
            need(x.day >= T, f"{i} moves in the past")
            by_day.setdefault(x.day, []).append((i, x))
            r = people[i]
            need("any" not in r.refused and x.to not in r.refused, f"{i} refused {x.to}")
            need(x.kind != "room" or "room" not in r.refused, f"{i} refused a room change")
        trips = journeys(ms)
        if trips and new and r.place != NO_BED:
            need(trips[0].day >= T + NOTICE_DAYS or trips[0] in case.yes.get(i, []), f"{i} got too little notice")
    for j in jobs:
        need(j.end == j.start + j.days, f"{j.id} has the wrong length")
        need(j.start >= T or any(k.id == j.id and k.start == j.start for k in case.jobs), f"{j.id} starts in the past")
    r_ok = lambda p, i: p == people[i].place or people[i].accepts(outs[p])
    nights = 0
    last = max([plan.finish] + [o.from_day for o in outs.values()]) + 1
    for t in range(T, last + 1):
        today_moves = by_day.get(t, [])
        for i, x in today_moves:
            if x.kind != "room":
                need(x.to != place[i], f"{i} moves to where they already are")
            else:
                need(x.to == place[i], f"{i} changes room in a flat they are not in")
            place[i], room[i] = x.to, x.room
        busy = [j for j in jobs if j.start <= t < j.end]
        need(len(busy) <= case.crews, f"Too many crews on day {t}")
        need(len({j.flat for j in busy}) == len(busy), f"Two jobs in one flat on day {t}")
        count, by_room = Counter(place.values()), Counter((place[i], room[i]) for i in place)
        for i, p in place.items():
            if p in outs:
                need(r_ok(p, i), f"{i} was sent somewhere they can't manage")
                need(outs[p].permit_checked and outs[p].group == people[i].group, f"{i} can't use {p}")
                need(t >= outs[p].from_day, f"{p} is not open on day {t}")
            elif p in flats:
                need(case.flat_group[p] == people[i].group, f"{i} is in the wrong flat")
                need(not any(x.closed and x.id == room[i] for x in flats[p].rooms), f"{i} sleeps in an unsafe room")
            else:
                nights += 1
        for p, o in outs.items():
            need(count[p] <= o.beds, f"{p} is overbooked on day {t}")
        for j in busy:
            if j.kind == "living":
                f = flats[j.flat]
                for x in f.rooms:
                    cap = beds_in_open_rooms(f).get(x.id, 0)
                    need(by_room[(f.id, x.id)] <= cap, f"{f.id} {x.id} is too full or closed on day {t}")
        for p in {x.to for i, x in today_moves if x.kind != "room" and x.to in flats}:
            finished = [j for j in jobs if j.flat == p and j.end <= t]
            need(all(j.end <= t for j in jobs if j.flat == p), f"Someone moves into {p} during works")
            cap = limit_with(flats[p], any(j.kind == "living" for j in finished), sum(j.kind == "bath" for j in finished))
            need(count[p] <= cap, f"Someone moves into {p} above its limit")
    count = Counter(place.values())
    by_room = Counter((place[i], room[i]) for i in place)
    for p, f in flats.items():
        mine = [j for j in jobs if j.flat == p]
        opened = any(j.kind == "living" for j in mine)
        cap = limit_with(f, opened, sum(j.kind == "bath" for j in mine))
        need(count[p] <= cap + plan.still_over.get(p, 0), f"{p} ends above its limit without saying so")
        if not plan.still_over.get(p):
            for x in f.rooms:
                need(by_room[(p, x.id)] <= x.places(opened), f"{p} {x.id} ends too full")
    need(sum(count[p] for p in outs) == plan.leaving, "The number leaving is wrong")
    return nights
