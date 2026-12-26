import pytest
from fastapi.testclient import TestClient

from building import demo_building, evaluate
from capacity import flat_capacity
from main import app

client = TestClient(app)


@pytest.mark.parametrize("args,limit,decided_by", [
    (([16, 14], 9, 2), 5, ["bedrooms"]),
    (([16, 14, 20], 9, 2), 8, ["toilets", "showers"]),
    (([16, 14, 20], 9, 3), 9, ["bedrooms", "kitchen"]),
    (([4.9], 9, 1), 0, ["bedrooms"]),
    (([30, 30], 20, 0, 3, 1), 6, ["showers"]),
])
def test_spec_examples(args, limit, decided_by):
    cap, _, why = flat_capacity(*args)
    assert (cap, why) == (limit, decided_by)


def test_rounds_each_room_down_separately():
    assert flat_capacity([9.9, 9.9], 20, 5)[0] == 2
    assert flat_capacity([5, 10, 15.0], 20, 5)[0] == 6


@pytest.mark.parametrize("args", [([10], 0, 1), ([0], 5, 1), ([10], 5, -1)])
def test_rejects_bad_input(args):
    with pytest.raises(ValueError):
        flat_capacity(*args)


def test_demo_matches_spec():
    r = evaluate(demo_building())
    assert [(o["limit"], o["over"]) for o in r] == [(40, 40), (64, 16), (72, 8)]
    assert [(o["living_changes"], o["bath_changes"]) for o in r] == [(0, 0), (8, 0), (8, 8)]


def test_beds_drawn_always_equal_limit():
    b = demo_building()
    b.flats[0].kitchen_m2 = 3
    b.flats[1].full_baths = 1
    for o in evaluate(b):
        for f in o["flats"]:
            assert sum(r["beds"] for r in f["rooms"]) == f["limit"]
            assert all(r["beds"] <= r["places"] for r in f["rooms"])


def test_no_pointless_works():
    b = demo_building()
    b.flats[0].kitchen_m2 = 3  # the kitchen decides, so neither change helps
    f = evaluate(b)[2]["flats"][0]
    assert (f["limit"], f["uses_living"], f["added_baths"]) == (3, False, 0)


def test_people_can_fit_in_another_flat():
    b = demo_building()
    for r in b.flats[0].rooms:
        r.people = 0
    o = evaluate(b)[1]
    assert o["over"] == 6 and sum(f["over"] for f in o["flats"]) == 14


def test_api():
    demo = client.get("/api/demo").json()
    r = client.post("/api/evaluate", json=demo)
    assert r.status_code == 200 and r.json()["options"][1]["limit"] == 64
    assert client.get("/api/rules").json()["rules"]["kitchen"]["value"] == 1
    demo["flats"][0]["kitchen_m2"] = 0
    assert client.post("/api/evaluate", json=demo).status_code == 422
