"""Invented residents, outside beds and work times for the demo."""
import random

from building import Building
from planner import Case, Outside, Resident, option_jobs

START_DATE = "2027-03-01"  # assumed day the building permit is ready
TARGET_DAY = 167  # 15 August 2027, before the 8 September deadline
WORK_DAYS = {"living": 10, "bath": 14}  # invented, needs a contractor
MAX_RESIDENTS = 200

OUTSIDE = [
    dict(id="A", name="Building A", group="men", beds=9, from_day=0, rent=750, permit="DEMO-001", permit_checked=True),
    dict(id="B", name="Building B", group="men", beds=8, from_day=21, rent=650, permit="DEMO-002", permit_checked=True),
    dict(id="C", name="Building C", group="women", beds=6, from_day=7, rent=700, permit="DEMO-003", permit_checked=True),
    dict(id="D", name="Building D", group="men", beds=10, from_day=0, rent=600, permit="Not checked", permit_checked=False),
]


def new_case(building: Building, option: str) -> Case:
    rng = random.Random(7)
    top = max(f.floor for f in building.flats)
    group = {f.id: "women" if f.floor == top and top > 1 else "men" for f in building.flats}
    residents = []
    for f in building.flats:
        n = 0
        for room in f.rooms:
            for _ in range(room.people):
                n += 1
                residents.append(Resident(
                    id=f"{f.id}-{n:02d}", group=group[f.id], home=f.id, place=f.id, room=room.id,
                    rent=rng.choice([600, 650, 700, 750]),
                    minutes={"home": rng.randrange(15, 45, 5), **{o["id"]: rng.randrange(15, 75, 5) for o in OUTSIDE}},
                ))
    return Case(building=building, option=option, flat_group=group, residents=residents,
                outside=[Outside(**o) for o in OUTSIDE], jobs=option_jobs(building, option, WORK_DAYS), target_day=TARGET_DAY)
