from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from agent import ChatUnavailable, chat
from building import Building, demo_building, evaluate
from capacity import GUIDE, RULES, RULES_VERSION
from cases import Accept, BadEvent, Event, Refuse, Store, engineer_view, resident_view, view
from demo_case import MAX_RESIDENTS
from planner import PlanError

app = FastAPI(title="Everyone Housed")
store = Store()


class NewCase(BaseModel):
    building: Building
    option: Literal["as_built", "living", "living_bath"]


class EventIn(BaseModel):
    version: int  # the version the sender was looking at
    event: Event


@app.get("/api/demo")
def demo() -> Building:
    return demo_building()


@app.get("/api/rules")
def rules():
    return {"version": RULES_VERSION, "guide": GUIDE, "rules": RULES}


@app.post("/api/evaluate")
def evaluate_building(building: Building):
    return {"rules_version": RULES_VERSION, "options": evaluate(building)}


@app.post("/api/cases")
def create_case(body: NewCase):
    if sum(f.people for f in body.building.flats) > MAX_RESIDENTS:
        raise HTTPException(422, f"The planner handles up to {MAX_RESIDENTS} residents for now")
    try:
        return view(store.new(body.building, body.option))
    except PlanError as e:
        raise HTTPException(503, f"No safe plan was found: {e}")


def _case(case_id: str):
    try:
        return store.get(case_id)
    except KeyError:
        raise HTTPException(404, "This plan doesn't exist")


def _event(case_id: str, version: int | None, event):
    try:
        run = store.event(case_id, version, event)
    except BadEvent as e:
        raise HTTPException(422, str(e))
    except PlanError as e:
        raise HTTPException(503, f"No safe plan was found, so nothing changed: {e}")
    if run is None:
        raise HTTPException(409, "The plan has just changed. Check it and try again")
    return run


@app.get("/api/cases/{case_id}")
def get_case(case_id: str):
    return view(_case(case_id))


@app.get("/api/cases/{case_id}/engineer")
def engineer_file(case_id: str):
    return engineer_view(_case(case_id))


@app.post("/api/cases/{case_id}/events")
def add_event(case_id: str, body: EventIn):
    _case(case_id)
    return view(_event(case_id, body.version, body.event))


# ---------- a resident's own page ----------

class Answer(BaseModel):
    answer: Literal["yes", "not_this", "no_move"]
    moves: list[dict]  # the offer they were looking at, so a yes can't land on a newer one


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _link(link: str):
    try:
        return store.by_link(link)
    except KeyError:
        raise HTTPException(404, "This link doesn't work")


@app.get("/api/resident/{link}")
def resident_page(link: str):
    return resident_view(*_link(link))


@app.post("/api/resident/{link}/answer")
def resident_answer(link: str, body: Answer):
    run, i = _link(link)
    if not body.moves or resident_view(run, i)["moves"] != body.moves:
        raise HTTPException(409, "Your offer has just changed. Please read the new one")
    event = Accept(type="accept", resident=i) if body.answer == "yes" else Refuse(type="refuse", resident=i, scope="this" if body.answer == "not_this" else "any")
    return resident_view(_event(run.id, run.version, event), i)


@app.post("/api/resident/{link}/chat")
def resident_chat(link: str, body: Message):
    _link(link)
    try:
        chat(store, link, body.text)
    except BadEvent as e:
        raise HTTPException(409, str(e))
    except ChatUnavailable as e:
        raise HTTPException(503, str(e))
    return resident_view(*_link(link))
