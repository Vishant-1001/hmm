import random

import pytest
from fastapi.testclient import TestClient

from building import demo_building
from cases import Accept, AcceptAll, Advance, Approve, BadEvent, Delay, LoseBeds, Needs, Refuse, UnsafeRoom, Store, apply, create, view
from main import app
from planner import Move, PlanError, check_plan


@pytest.fixture(scope="module")
def living():
    return apply(create(demo_building(), "living"), Approve(type="approve"))


@pytest.mark.parametrize("option,leaving", [("living", 16), ("living_bath", 8)])
def test_demo_reaches_the_calculators_limit(option, leaving):
    p = create(demo_building(), option).case.plan  # make_plan replays it with check_plan
    assert (p.leaving, p.still_over, p.late_days, p.nights_without_bed) == (leaving, {}, 0, 0)


def test_shortage_is_reported_not_hidden():
    run = create(demo_building(), "as_built")
    # 40 must go. Checked beds: 17 for men, 6 for women. Building D's 10 are unchecked.
    assert run.case.plan.leaving == 23
    assert view(run)["beds_needed"] == {"men": 13, "women": 4}


def test_delay_and_refusal(living):
    job = min(living.case.plan.jobs, key=lambda j: j.start)
    run = apply(apply(living, AcceptAll(type="accept_all")), Advance(type="advance", to_day=job.start + 2))
    late = apply(run, Delay(type="delay", job=job.id, days=9))
    new = next(j for j in late.case.plan.jobs if j.id == job.id)
    assert (new.start, new.end) == (job.start, job.end + 9)
    # Everyone who didn't change keeps their yes; everyone who did is asked again.
    for i, xs in late.case.plan.moves.items():
        assert late.case.yes.get(i, []) == [x for x in xs if x in run.case.yes.get(i, [])]

    i, moves = next((i, m) for i, m in late.case.plan.moves.items() if m[0].kind != "return")
    said_no = apply(late, Refuse(type="refuse", resident=i))
    assert all((x.kind == "room" if moves[0].kind == "room" else x.to == moves[0].to) is False for x in said_no.case.plan.moves.get(i, []))
    assert said_no.case.plan.nights_without_bed == 0


def test_refusing_everything_means_no_moves(living):
    i = next(r.id for r in living.case.residents if r.room == "l1" and living.case.plan.moves.get(r.id))
    run = apply(living, Refuse(type="refuse", resident=i, scope="any"))
    assert i not in run.case.plan.moves
    flat = i.split("-")[0]
    assert next(j for j in run.case.plan.jobs if j.flat == flat).start is None  # their room stays open


def test_time_stops_for_an_unanswered_move(living):
    first = min(x.day for xs in living.case.plan.moves.values() for x in xs)
    run = apply(living, Advance(type="advance", to_day=100))
    assert run.case.today == first and not run.past
    with pytest.raises(BadEvent):
        apply(run, Advance(type="advance", to_day=100))
    assert living.case.today == 0  # the original is untouched


def test_whole_run_reaches_the_plan(living):
    run = apply(apply(living, AcceptAll(type="accept_all")), Advance(type="advance", to_day=living.case.plan.finish + 1))
    assert not run.case.plan.moves
    assert sum(r.place in "ABC" for r in run.case.residents) == 16
    with pytest.raises(BadEvent):
        apply(run, Delay(type="delay", job=run.case.jobs[0].id, days=3))


def test_checker_catches_broken_plans(living):
    c = living.case
    mover = next(i for i, m in c.plan.moves.items() if m[0].kind == "leave" and c.flat_group[i[:3]] == "men")

    day = c.plan.moves[mover][0].day

    def broken(change):
        p = c.plan.model_copy(deep=True)
        change(p)
        with pytest.raises(PlanError) as e:
            check_plan(c, p)
        return str(e.value)

    assert "can't use D" in broken(lambda p: p.moves[mover].__setitem__(0, Move(day=day, kind="leave", to="D")))
    assert "can't use C" in broken(lambda p: p.moves[mover].__setitem__(0, Move(day=day, kind="leave", to="C")))
    assert "not open" in broken(lambda p: p.moves[mover].__setitem__(0, Move(day=3, kind="leave", to="B")))
    assert "notice" in broken(lambda p: p.moves[mover].__setitem__(0, Move(day=1, kind="leave", to="A")))
    assert "too full" in broken(lambda p: p.moves.pop(mover))
    few = c.model_copy(deep=True)
    few.outside[0].beds = few.outside[1].beds = 1
    with pytest.raises(PlanError, match="overbooked"):
        check_plan(few, c.plan)
    assert "number leaving" in broken(lambda p: setattr(p, "leaving", 3))

    def all_at_once(p):
        for j in p.jobs:
            j.start, j.end = 5, 5 + j.days
    assert "crews" in broken(all_at_once)


@pytest.mark.parametrize("seed", range(4))
def test_random_events_never_break_a_rule(seed):
    """apply() replays the whole plan after every event, so any broken rule raises."""
    rng = random.Random(seed)
    b = demo_building()
    for f in b.flats:  # uneven flats, some with spare places
        for r in f.rooms:
            r.people = rng.randint(0, 4)
    run = create(b, rng.choice(["living", "living_bath"]))
    for _ in range(6):
        kind = rng.choice(["delay", "refuse", "refuse_any", "beds", "room", "go", "go"])
        asked = sorted(run.case.plan.moves)
        jobs = [j for j in run.case.plan.jobs if j.end is None or j.end > run.case.today]
        if kind == "delay" and jobs:
            run = apply(run, Delay(type="delay", job=rng.choice(jobs).id, days=rng.randint(1, 20)))
        elif kind.startswith("refuse") and asked:
            run = apply(run, Refuse(type="refuse", resident=rng.choice(asked), scope="any" if kind == "refuse_any" else "this"))
        elif kind == "beds" and (o := rng.choice(run.case.outside)).beds:
            run = apply(run, LoseBeds(type="lose_beds", outside=o.id, beds=rng.randint(1, o.beds)))
        elif kind == "room":
            f = rng.choice(run.case.building.flats)
            try:
                run = apply(run, UnsafeRoom(type="unsafe_room", flat=f.id, room=rng.choice(f.rooms).id))
            except BadEvent:
                pass
        else:
            run = apply(run, Approve(type="approve"))
            run = apply(run, AcceptAll(type="accept_all"))
            run = apply(run, Advance(type="advance", to_day=run.case.today + rng.randint(1, 15)))


def test_api_ignores_a_repeated_event(living, tmp_path, monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr("main.store", Store(tmp_path))
    from main import store
    store.runs[living.id] = living
    i = next(iter(living.case.plan.moves))
    body = {"version": living.version, "event": {"type": "accept", "resident": i}}
    url = f"/api/cases/{living.id}/events"
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 409
    assert client.post(url, json={"version": living.version + 1, "event": {"type": "delay", "job": "nope", "days": 3}}).status_code == 422
    assert client.get("/api/cases/missing").status_code == 404


def _settled(living):
    """Day 25: people are living in the outside buildings."""
    return apply(apply(living, AcceptAll(type="accept_all")), Advance(type="advance", to_day=25))


def test_lost_beds_move_people_the_same_night(living):
    run = _settled(living)
    there = sum(r.place == "B" for r in run.case.residents)
    a = next(o for o in run.case.outside if o.id == "B")
    lost = apply(run, LoseBeds(type="lose_beds", outside="B", beds=a.beds - there + 1))
    [r] = [r for r in lost.case.residents if r.place == "none"]
    moves = lost.case.plan.moves[r.id]
    assert moves[0].day == 25 and lost.case.plan.nights_without_bed == 0  # Building A has room


def test_nights_without_a_bed_are_counted(living):
    run = _settled(living)
    for o in ("A", "B"):
        beds = next(x.beds for x in run.case.outside if x.id == o)
        run = apply(run, LoseBeds(type="lose_beds", outside=o, beds=beds))
    urgent = next((r.id for r in run.case.residents if r.place == "none" and run.case.plan.moves.get(r.id)), None)
    if urgent:
        assert urgent in apply(run, Accept(type="accept", resident=urgent)).case.yes  # no wait for the owner
    stranded = sum(r.place == "none" for r in run.case.residents)
    assert stranded and run.case.plan.nights_without_bed > 0 and not run.approved
    run = apply(apply(run, Approve(type="approve")), AcceptAll(type="accept_all"))
    later = apply(run, Advance(type="advance", to_day=26))
    assert later.case.nights_past > 0


def test_unsafe_room_is_emptied_and_stays_empty(living):
    run = apply(living, UnsafeRoom(type="unsafe_room", flat="101", room="b1"))
    assert not any(r.place == "101" and r.room == "b1" for r in run.case.residents)
    assert not any(x.to == "101" and x.room == "b1" for xs in run.case.plan.moves.values() for x in xs)


def test_needs_are_respected(living):
    outs = {o.id: o for o in living.case.outside}
    i, x = next((i, m[0]) for i, m in living.case.plan.moves.items() if m[0].to in outs)
    run = apply(living, Needs(type="needs", resident=i, max_rent=outs[x.to].rent - 1))
    assert all(m.to not in outs or outs[m.to].rent < outs[x.to].rent for m in run.case.plan.moves.get(i, []))


def test_owner_must_approve_first():
    run = create(demo_building(), "living")
    with pytest.raises(BadEvent, match="approve"):
        apply(run, AcceptAll(type="accept_all"))


def test_cases_survive_a_restart(living, tmp_path):
    Store(tmp_path)._save(living)
    assert Store(tmp_path).get(living.id) == living
    with pytest.raises(KeyError):
        Store(tmp_path).get("../secrets")
