"""The chat loop with a scripted stand-in for Claude. It doesn't test how well Claude talks."""
from types import SimpleNamespace

import pytest
from anthropic.types.beta import BetaTextBlock, BetaToolUseBlock
from fastapi.testclient import TestClient

import main
from agent import ChatUnavailable, chat
from building import demo_building
from cases import Approve, Store, apply, create


class Fake:
    def __init__(self, *turns):
        self.turns, self.sent = list(turns), []
        self.beta = SimpleNamespace(messages=self)

    def create(self, **kw):
        self.sent.append([*kw["messages"]])
        blocks = self.turns.pop(0)
        return SimpleNamespace(content=blocks, stop_reason="tool_use" if blocks[0].type == "tool_use" else "end_turn")


def say(text):
    return [BetaTextBlock(type="text", text=text)]


def use(name, **args):
    return [BetaToolUseBlock(type="tool_use", id="t1", name=name, input=args)]


@pytest.fixture(scope="module")
def base():
    return apply(create(demo_building(), "living"), Approve(type="approve"))


@pytest.fixture
def room(base, tmp_path, monkeypatch):
    store = Store(tmp_path)
    store._save(base)
    monkeypatch.setattr(main, "store", store)
    i = next(i for i, m in base.case.plan.moves.items() if m[0].kind == "leave")
    return store, base.id, i, f"{base.id}.{base.keys[i]}"


def test_refusal_in_chat_replans(room):
    store, case, i, link = room
    old = store.get(case).case.plan.moves[i][0]
    chat(store, link, "Too far from my work", Fake(use("save_needs", refuses_this_offer=True), say("I've noted that.")))
    run = store.get(case)
    assert old.to in next(r for r in run.case.residents if r.id == i).refused
    assert [m["role"] for m in run.chats[i]] == ["user", "assistant", "user", "assistant"]


def test_history_is_only_added_to(room):
    store, _, _, link = room
    chat(store, link, "Hi", Fake(use("look_up_my_offer"), say("Hello")))
    second = Fake(say("Bye"))
    first_saved = store.by_link(link)[0].chats[store.by_link(link)[1]]
    chat(store, link, "Thanks", second)
    assert second.sent[0][:-1] == first_saved


def test_ai_has_no_way_to_say_yes(room):
    store, case, i, link = room
    fake = Fake(use("accept_offer"), say("Please press Yes."))
    chat(store, link, "I accept", fake)
    assert fake.sent[1][-1]["content"][0]["is_error"]
    assert i not in store.get(case).case.yes


def test_question_reaches_the_owner_but_the_chat_does_not(room):
    store, case, i, link = room
    chat(store, link, "My secret reason", Fake(use("ask_a_person", question="Can I keep my locker?"), say("Passed on.")))
    seen = TestClient(main.app).get(f"/api/cases/{case}").text
    assert "locker" in seen and "secret reason" not in seen


def test_endless_tool_calls_stop(room):
    with pytest.raises(ChatUnavailable):
        chat(room[0], room[3], "Hi", Fake(*[use("look_up_my_offer") for _ in range(9)]))


def test_resident_page(room):
    store, case, i, link = room
    api = TestClient(main.app)
    page = api.get(f"/api/resident/{link}").json()
    assert page["id"] == i and page["moves"]
    assert api.get(f"/api/resident/{case}.wrong").status_code == 404
    assert api.post(f"/api/resident/{link}/answer", json={"answer": "yes", "moves": []}).status_code == 409  # an old offer
    assert api.post(f"/api/resident/{link}/answer", json={"answer": "yes", "moves": page["moves"]}).json()["answered"]


def test_without_a_key_the_page_says_so(room, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(room[0].folder))
    r = TestClient(main.app).post(f"/api/resident/{room[3]}/chat", json={"text": "Hello"})
    assert r.status_code == 503 and "isn't set up" in r.json()["detail"]
