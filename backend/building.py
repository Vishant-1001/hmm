"""The building model, the invented demo building, and the layout options."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from capacity import flat_capacity, room_places


class Room(BaseModel):
    id: str
    name: str
    kind: Literal["bedroom", "living"]
    area_m2: float = Field(gt=0, le=500, allow_inf_nan=False)
    people: int = Field(ge=0, le=50)  # people sleeping here today
    closed: bool = False  # unsafe, so nobody may sleep here

    def places(self, living_used: bool) -> int:
        """Legal beds here. A living room counts only once it is converted."""
        usable = not self.closed and (living_used or self.kind == "bedroom")
        return room_places(self.area_m2) if usable else 0


class Flat(BaseModel):
    id: str
    floor: int
    rooms: list[Room] = Field(min_length=1, max_length=20)
    kitchen_m2: float = Field(gt=0, le=500, allow_inf_nan=False)
    full_baths: int = Field(ge=0, le=20)
    toilets: int = Field(0, ge=0, le=20)
    showers: int = Field(0, ge=0, le=20)

    @property
    def people(self) -> int:
        return sum(r.people for r in self.rooms)


class Building(BaseModel):
    name: str
    flats: list[Flat] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({f.id for f in self.flats}) != len(self.flats):
            raise ValueError("Flat ids must be unique")
        return self


OPTIONS = [
    ("as_built", "As it is", False, False),
    ("living", "Use living rooms", True, False),
    ("living_bath", "Also add a bathroom", True, True),
]


def _capacity(flat: Flat, living: bool, extra_bath: int):
    areas = [r.area_m2 for r in flat.rooms if not r.closed and (living or r.kind == "bedroom")]
    return flat_capacity(areas, flat.kitchen_m2, flat.full_baths + extra_bath, flat.toilets, flat.showers)


def evaluate_flat(flat: Flat, allow_living: bool, allow_bath: bool) -> dict:
    """Make a change only where it raises this flat's limit."""
    choices = [(False, 0)]
    if allow_living:
        choices.append((True, 0))
    if allow_bath:
        choices += [(False, 1), (True, 1)]
    # max() keeps the first of equal results, so the least work wins a tie.
    living, bath = max(choices, key=lambda c: _capacity(flat, *c)[0])
    cap, limits, decided_by = _capacity(flat, living, bath)

    # Spread the allowed beds over the rooms. This is a drawing, not a move plan.
    left, rooms = cap, []
    for r in flat.rooms:
        places = r.places(living)
        beds = min(places, left)
        left -= beds
        rooms.append({"id": r.id, "places": places, "beds": beds})
    return {
        "id": flat.id, "people": flat.people, "limit": cap, "limits": limits, "decided_by": decided_by,
        "over": max(0, flat.people - cap), "uses_living": living, "added_baths": bath, "rooms": rooms,
    }


def evaluate(building: Building) -> list[dict]:
    people = sum(f.people for f in building.flats)
    out = []
    for key, label, living, bath in OPTIONS:
        flats = [evaluate_flat(f, living, bath) for f in building.flats]
        limit = sum(f["limit"] for f in flats)
        out.append({
            "id": key, "label": label, "limit": limit, "people": people,
            "over": max(0, people - limit),
            "living_changes": sum(f["uses_living"] for f in flats),
            "bath_changes": sum(f["added_baths"] for f in flats),
            "flats": flats,
        })
    return out


def demo_building() -> Building:
    """Invented: eight identical flats with ten people each."""
    return Building(name="Demo building", flats=[
        Flat(id=f"{floor}0{n}", floor=floor, kitchen_m2=9, full_baths=2, rooms=[
            Room(id="b1", name="Bedroom 1", kind="bedroom", area_m2=16, people=4),
            Room(id="b2", name="Bedroom 2", kind="bedroom", area_m2=14, people=3),
            Room(id="l1", name="Living room", kind="living", area_m2=20, people=3),
        ]) for floor in range(1, 5) for n in (1, 2)
    ])
