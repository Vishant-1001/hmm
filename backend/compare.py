"""Does the planner help? Compare it with simpler methods on invented buildings.

Every method faces the same building, late works, refusals and lost beds. None is told in advance.
The simpler methods aren't left helpless: when their plan breaks, each person is sent to
any free suitable bed that day, and works wait until the room is empty.

Run: python compare.py 40
"""
import json
import random
import statistics
import sys
import time
from collections import Counter

from building import Building, Flat, Room
from cases import AcceptAll, Advance, Approve, Delay, LoseBeds, Running, _replan, apply
from demo_case import new_case
from planner import NO_BED, Case, Move, Plan, beds_in_open_rooms, journeys, limit_with, make_plan

LAST_DAY = 400


def make_world(seed: int):
    """A building, and the surprises that will happen in it. Written before any tuning."""
    rng = random.Random(seed)
    flats = []
    for k in range(rng.randint(4, 7)):
        rooms = [Room(id=f"b{n}", name=f"Bedroom {n}", kind="bedroom", area_m2=rng.randint(10, 20), people=rng.randint(2, 5)) for n in (1, 2)]
        rooms.append(Room(id="l1", name="Living room", kind="living", area_m2=rng.randint(15, 25), people=rng.randint(0, 4)))
        flats.append(Flat(id=f"{k // 2 + 1}0{k % 2 + 1}", floor=k // 2 + 1, rooms=rooms, kitchen_m2=rng.randint(7, 11), full_baths=2))
    case = new_case(Building(name=f"Test {seed}", flats=flats), "living")
    return case, {
        "late": {j.id: rng.choice([0, 0, 0, 5, 10, 15]) for j in case.jobs},
        "refuses": {r.id: {o.id for o in case.outside if rng.random() < 0.2} for r in case.residents},
        "loss": (rng.choice(["A", "B"]), rng.randint(1, 3), rng.randint(15, 45)),
    }


def score(case, nights, finish, moves, place):
    outs = {o.id for o in case.outside}
    count = Counter(place.values())
    over = sum(max(0, count[f.id] - limit_with(f, any(j.flat == f.id and j.kind == "living" and j.end is not None for j in case.jobs), 0)) for f in case.building.flats)
    return {"nights": nights, "finish": finish, "moves": moves, "left": sum(p in outs for p in place.values()), "over": over + count[NO_BED]}


def ours(case: Case, world) -> dict:
    """The planner with answers and replanning, driven through the same events as the app."""
    case = case.model_copy(deep=True)
    case.plan = make_plan(case)
    run = Running(id="test", case=case, approved=True)
    late, loss = dict(world["late"]), world["loss"]
    while True:
        c = run.case
        while True:  # ask everyone; those who refuse get a new plan
            no = [r for r in c.residents if any(x.to in world["refuses"][r.id] - r.refused for x in c.plan.moves.get(r.id, []))]
            if not no:
                break
            for r in no:
                r.refused |= {x.to for x in c.plan.moves[r.id]} & world["refuses"][r.id]
            _replan(run)
        run = apply(apply(run, Approve(type="approve")), AcceptAll(type="accept_all"))
        c = run.case
        days = [x.day + 1 for xs in c.plan.moves.values() for x in xs] + [j.start + 1 for j in c.plan.jobs if j.start is not None and late[j.id]]
        days += [loss[2]] if loss else []
        days = [d for d in days if d > c.today]
        if not days:
            break
        run = apply(run, Advance(type="advance", to_day=min(days)))
        for j in run.case.jobs:
            if j.start is not None and j.start < run.case.today and late[j.id]:
                run = apply(run, Delay(type="delay", job=j.id, days=late[j.id]))
                late[j.id] = 0
        if loss and run.case.today >= loss[2]:
            run = apply(run, LoseBeds(type="lose_beds", outside=loss[0], beds=loss[1]))
            loss = None
    c = run.case
    for j in c.plan.jobs:
        next(k for k in c.jobs if k.id == j.id).end = j.end
    finish = max([x.day for xs in run.past.values() for x in xs] + [j.end or 0 for j in c.jobs] + [0])
    stuck = sum(r.place == NO_BED for r in c.residents)
    nights = c.nights_past + stuck * max(0, finish - c.today)
    return score(c, nights, finish, sum(len(journeys(xs)) for xs in run.past.values()), {r.id: r.place for r in c.residents})


def waves(case: Case) -> Plan:
    """Two flats every two weeks. Those over the limit leave first; others return after the wave."""
    moves, jobs = {}, []
    todo = {j.flat: j for j in case.jobs}
    for k, f in enumerate(case.building.flats):
        j, people = todo.get(f.id), [r for r in case.residents if r.place == f.id]
        day = 3 + 14 * (k // case.crews)
        go = max(0, len(people) - limit_with(f, bool(j), 0))
        away = max(go, len(people) - sum(beds_in_open_rooms(f).values())) if j else go
        people.sort(key=lambda r: (r.room != "l1", r.id))
        for n, r in enumerate(people[:away]):
            moves[r.id] = [Move(day=day, kind="leave", to="")] if n < go else [Move(day=day, kind="temporary", to=""), Move(day=day + 14, kind="return", to=f.id)]
        if j:
            jobs.append(j.model_copy(update={"start": day, "end": day + j.days}))
    return Plan(jobs=jobs, moves=moves, finish=0, late_days=0, leaving=0, still_over={}, best_possible=False)


def clear_out(case: Case) -> Plan:
    """Everyone out on day 3, all works, then as many back as the limit allows."""
    moves, jobs, end = {}, [], 3
    for k, j in enumerate(case.jobs):
        start = 3 + (k // case.crews) * j.days
        jobs.append(j.model_copy(update={"start": start, "end": start + j.days}))
        end = max(end, start + j.days)
    for r in case.residents:
        moves[r.id] = [Move(day=3, kind="temporary", to=""), Move(day=end, kind="return", to=r.home)]
    return Plan(jobs=jobs, moves=moves, finish=0, late_days=0, leaving=0, still_over={}, best_possible=False)


def follow(case: Case, plan: Plan, world, force: bool = False) -> dict:
    """Carry out a fixed plan day by day. `force` puts people out even if no bed is free."""
    case = case.model_copy(deep=True)
    outs = {o.id: o for o in case.outside if o.permit_checked}
    flats = {f.id: f for f in case.building.flats}
    work = {j.flat: j for j in case.jobs}
    for j in case.jobs:
        planned = next(p for p in plan.jobs if p.id == j.id)
        j.days += world["late"][j.id]
        j.start, j.end = None, None
        planned.end = None
    due = {p.flat: p.start for p in plan.jobs if p.start is not None}
    todo = {i: list(journeys(ms)) for i, ms in plan.moves.items()}
    people = {r.id: r for r in case.residents}
    place = {r.id: r.place for r in case.residents}
    nights = moves = finish = 0

    def free_bed(i, day, want):
        r, count = people[i], Counter(place.values())
        ok = [p for p, o in outs.items() if o.group == r.group and o.from_day <= day and count[p] < o.beds and p not in world["refuses"][i]]
        return want if want in ok else min(ok, key=lambda p: r.minutes[p], default=None)

    def ready(f, day):
        done = f not in due or (work[f].end is not None and work[f].end <= day)
        return done and Counter(place.values())[f] < limit_with(flats[f], f in due, 0)

    for day in range(LAST_DAY):
        if day == world["loss"][2]:
            p, n = world["loss"][:2]
            outs[p].beds -= n
            there = sorted(i for i in place if place[i] == p)
            for i in there[: max(0, len(there) - outs[p].beds)]:
                place[i] = NO_BED
        for i in place:
            queue = todo.get(i, [])
            while queue and queue[0].day <= day:
                x = queue[0]
                if x.kind in ("return", "other_flat"):
                    if place[i] == x.to:
                        queue.pop(0)
                        continue
                    if not ready(x.to, day):
                        break
                    to = x.to
                else:
                    to = place[i] if place[i] in outs else free_bed(i, day, x.to) or (NO_BED if force else None)
                    if to is None:
                        break
                if to != place[i]:
                    place[i], moves, finish = to, moves + (to != NO_BED), max(finish, day)
                queue.pop(0)
            if place[i] == NO_BED:
                home = people[i].home
                to = home if ready(home, day) else free_bed(i, day, None)
                if to:
                    place[i], moves, finish = to, moves + 1, max(finish, day)
        busy = sum(j.start is not None and j.end > day for j in case.jobs)
        for f in sorted(due, key=due.get):
            j = work[f]
            if j.start is None and due[f] <= day and busy < case.crews and Counter(place.values())[f] <= sum(beds_in_open_rooms(flats[f]).values()):
                j.start, j.end, busy = day, day + j.days, busy + 1
                finish = max(finish, j.end)
        nights += sum(p == NO_BED for p in place.values())
        waiting = any(j.start is None and j.flat in due or (j.end or 0) > day for j in case.jobs)
        if day > world["loss"][2] and not waiting and not any(todo.values()) and NO_BED not in place.values():
            break
    return score(case, nights, finish, moves, place)


def main(n: int):
    methods = {"Our planner, with replanning": [], "Our planner, one plan only": [], "Two-week waves": [], "Clear everyone out": []}
    slow = time.time()
    for seed in range(1000, 1000 + n):
        case, world = make_world(seed)
        once = case.model_copy(deep=True)
        plan = make_plan(once)
        for name, result in zip(methods, (ours(case, world), follow(case, plan, world), follow(case, waves(case), world), follow(case, clear_out(case), world, force=True))):
            methods[name].append(result)
    out = {"buildings": n, "seconds": round(time.time() - slow), "results": {
        name: {**{k: round(statistics.mean(r[k] for r in rs), 1) for k in rs[0]}, "all_legal": sum(r["over"] == 0 for r in rs)} for name, rs in methods.items()}}
    print(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    result = main(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
    with open("comparison.json", "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
