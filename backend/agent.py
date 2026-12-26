"""The AI that talks with one resident.

It can only act for the resident whose link was opened, through three tools. It has no tool
to say yes for them: consent comes from the button on their page.
"""
import json
import threading

import anthropic
from anthropic import beta_tool

from cases import AskPerson, BadEvent, Needs, Refuse, Store, resident_view
from planner import PlanError

MODEL = "claude-opus-5-6"
MAX_STEPS = 6

SYSTEM = """You help one resident of a shared building in Dubai whose building must reduce how many people live in it. You speak for no one else.

What you do:
- Reply in the resident's language, in short plain sentences. They may be worried. Be kind and direct.
- Look up their current offer before you talk about it. Never guess a date, rent, place or trip time.
- Learn what matters to them: the most rent they can pay and the longest trip to work. Save it when they tell you.
- When they turn an offer down, record it and tell them the new result.
- If nothing suitable exists, say so honestly.

Limits:
- You cannot say yes for them. If they want to accept, ask them to press Yes on this page.
- Never pressure them. Refusing is allowed, and staying silent is not a yes.
- Never promise a bed, a date or a legal outcome, and never say a building is legal or safe.
- Never ask about immigration status, passports, visas, Emirates ID or bank details. If they share these, don't repeat them.
- You know nothing about other residents and must say so if asked.
- For legal questions, threats, health needs, danger, or anything you can't settle, use ask_a_person.
- Days in tool results are counted from start_date. Say real dates to the resident."""


class ChatUnavailable(RuntimeError):
    pass


_busy: set[str] = set()
_busy_lock = threading.Lock()


def _tools(store: Store, case_id: str, resident: str) -> list:
    def now() -> str:
        run = store.get(case_id)
        r = next(r for r in run.case.residents if r.id == resident)
        facts = {k: v for k, v in resident_view(run, resident).items() if k != "chat"}
        facts["plan_approved_by_owner"] = run.approved
        facts["other_permitted_buildings"] = [
            {"name": o.name, "rent": o.rent, "minutes_to_work": r.minutes[o.id], "opens_day": o.from_day, "refused_before": o.id in r.refused}
            for o in run.case.outside if o.permit_checked and o.group == r.group
        ]
        return json.dumps(facts, ensure_ascii=False)

    @beta_tool
    def look_up_my_offer() -> str:
        """Get this resident's current offer, rent, trip to work, saved limits, and the checked permitted buildings. A listed building may be full."""
        return now()

    @beta_tool
    def save_needs(max_rent: int | None = None, max_trip_minutes: int | None = None, refuses_this_offer: bool = False, refuses_every_move: bool = False) -> str:
        """Save what the resident told you and rebuild the plan if needed. Returns their new situation. Only pass what they clearly said.

        Args:
            max_rent: Most rent they can pay each month, in AED.
            max_trip_minutes: Longest trip to work they can manage, one way.
            refuses_this_offer: True only if they clearly turned down the current offer.
            refuses_every_move: True only if they clearly said they won't move at all.
        """
        before = store.get(case_id).case.plan.moves.get(resident, [])
        if max_rent is not None or max_trip_minutes is not None:
            store.event(case_id, None, Needs(type="needs", resident=resident, max_rent=max_rent, max_minutes=max_trip_minutes))
        after = store.get(case_id).case.plan.moves.get(resident, [])
        # Their new limits may already have replaced the offer they turned down.
        if after and (refuses_every_move or (refuses_this_offer and after[:1] == before[:1])):
            store.event(case_id, None, Refuse(type="refuse", resident=resident, scope="any" if refuses_every_move else "this"))
        return now()

    @beta_tool
    def ask_a_person(question: str) -> str:
        """Pass a question to the building's human contact, who will see it with the resident's code.

        Args:
            question: The question in English, in one or two sentences, without private reasons they didn't ask you to share.
        """
        store.event(case_id, None, AskPerson(type="ask_person", resident=resident, question=question[:500]))
        return "Passed on. A person will contact them. No time was promised."

    return [look_up_my_offer, save_needs, ask_a_person]


def _run(tools: dict, block) -> dict:
    out = {"type": "tool_result", "tool_use_id": block.id}
    try:
        return {**out, "content": tools[block.name].call(block.input)}
    except (BadEvent, PlanError, ValueError, KeyError) as e:
        return {**out, "content": f"That didn't work: {e}", "is_error": True}


def chat(store: Store, link: str, text: str, client=None) -> None:
    """Add the resident's message, let the AI act and answer, then save the conversation."""
    run, resident = store.by_link(link)
    with _busy_lock:
        if link in _busy:
            raise BadEvent("Please wait for the reply first")
        _busy.add(link)
    try:
        client = client or anthropic.Anthropic(timeout=60)
        tools = _tools(store, run.id, resident)
        by_name = {t.name: t for t in tools}
        # Only ever added to: the model rejects a conversation whose past was edited.
        messages = [*run.chats.get(resident, []), {"role": "user", "content": text}]
        for _ in range(MAX_STEPS):
            reply = client.beta.messages.create(
                model=MODEL, max_tokens=16000, system=SYSTEM, tools=tools, messages=messages,
                output_config={"effort": "low"}, cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            )
            if reply.stop_reason not in ("end_turn", "tool_use"):
                raise ChatUnavailable("The assistant couldn't answer that. You can use the buttons, or ask for a person.")
            messages.append({"role": "assistant", "content": [b.to_dict() for b in reply.content]})
            if reply.stop_reason == "end_turn":
                store.save_chat(run.id, resident, messages)
                return
            messages.append({"role": "user", "content": [_run(by_name, b) for b in reply.content if b.type == "tool_use"]})
        raise ChatUnavailable("The assistant took too long. Please try again.")
    except (anthropic.AuthenticationError, anthropic.CredentialsError):
        raise ChatUnavailable("The assistant isn't set up yet. You can still use the buttons.")
    except anthropic.RateLimitError:
        raise ChatUnavailable("The assistant is busy. Please try again in a minute.")
    except anthropic.APIStatusError:
        raise ChatUnavailable("The assistant had a problem. Please try again.")
    except anthropic.APIConnectionError:
        raise ChatUnavailable("The assistant can't be reached. You can still use the buttons.")
    except (anthropic.AnthropicError, TypeError) as e:
        if "auth" not in str(e).lower() and "credential" not in str(e).lower():
            raise
        raise ChatUnavailable("The assistant isn't set up yet. You can still use the buttons.")
    finally:
        with _busy_lock:
            _busy.discard(link)
