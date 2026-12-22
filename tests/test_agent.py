"""The LangGraph agents, with rules and with a stand-in for Gemini."""

from datetime import date, datetime, timedelta

import pytest
from langchain_core.messages import AIMessage

from app.agent import coach_graph, llm, planner_graph, rules
from app.db import Session
from app.models import Block, Plan
from app.services import demo, store


def steps(events):
    return [e["step"]["node"] for e in events if e["event"] == "step"]


def test_plan_waits_for_approval_then_applies(full):
    plan = store.proposed_plan()
    assert plan and plan.changes and plan.note
    before = {b.id for b in store.blocks(date.today(), statuses=("planned",))}
    store.apply_plan(plan)
    Session.commit()
    after = store.blocks(date.today(), statuses=("planned",))
    assert store.active_plan().id == plan.id and before.isdisjoint(b.id for b in after)
    for a, b in zip(after, after[1:]):
        assert a.day != b.day or a.end <= b.start


@pytest.mark.parametrize("day, hour, minute", [(14, 0, 5), (15, 6, 45), (16, 18, 0), (18, 21, 15), (19, 10, 30), (20, 23, 55)])
def test_replanning_is_safe_at_any_time_of_day(app, clock, client, day, hour, minute):
    clock.move_to(datetime(2026, 9, day, hour, minute).astimezone())
    demo.load()
    running = [b for b in store.blocks(date.today(), date.today(), ("planned",)) if b.start <= store.now_minutes()]
    store.apply_plan(store.proposed_plan())
    Session.commit()
    after = store.blocks(date.today(), statuses=("planned",))
    assert all(b in after for b in running)  # a session that has started is left alone
    for a, b in zip(after, after[1:]):
        assert a.day != b.day or a.end <= b.start
    for path in ("/", "/plan", "/progress", "/agent"):
        assert client.get(path).status_code == 200


def test_no_change_needed_stops_early(full):
    store.apply_plan(store.proposed_plan())
    Session.commit()
    events = list(planner_graph.stream("Daily check", force=False))
    assert steps(events) == ["observe", "recall", "decide"] and events[-1]["plan_id"] is None


def test_tight_time_loops_through_adjust(full):
    for s in store.subjects():
        s.exam_date = date.today() + timedelta(3)
    Session.commit()
    seen = steps(planner_graph.stream("Exams moved up"))
    assert seen.count("schedule") == 3 and seen.count("adjust") == 2
    assert store.proposed_plan().issues[0]["code"] == "does_not_fit"


def test_sessions_placed_by_hand_survive_a_replan(full):
    b = next(b for b in store.blocks(date.today() + timedelta(1), statuses=("planned",)))
    assert store.move_block(b, b.day, 14 * 60) is None
    Session.commit()
    store.apply_plan(Session.get(Plan, planner_graph.run("Again")["plan_id"]))
    Session.commit()
    kept = Session.get(Block, b.id)
    assert (kept.status, kept.start) == ("planned", 14 * 60)
    for other in store.blocks(b.day, b.day, ("planned",)):
        assert other.id == b.id or other.end <= kept.start or other.start >= kept.end


def test_forgotten_pattern_is_not_learned_again(full):
    m = next(m for m in store.memories() if m.source == "noticed")
    m.status = "muted"
    Session.commit()
    store.learn_patterns()
    assert m.id not in {x.id for x in store.memories()}


@pytest.mark.parametrize("text, names", [
    ("What should I study today?", ["get_schedule"]),
    ("I can't study after 9pm on weekdays", ["keep_time_free", "replan"]),
    ("I only focus for 30 min at a time", ["remember_preference", "replan"]),
    ("Focus more on Machine Learning", ["remember_preference", "replan"]),
    ("How am I doing?", ["get_progress"]),
    ("Why is Sampling theorem there?", ["explain_session"]),
])
def test_rules_choose_the_right_tools(full, text, names):
    assert [c["name"] for c in rules.plan_calls(text)] == names


def test_rules_read_times(full):
    args = rules.plan_calls("I can't study after 9pm on weekdays")[0]["args"]
    assert args["start"] == "21:00" and len(args["weekdays"]) == 5
    args = rules.plan_calls("busy tomorrow between 5 and 7 pm")[0]["args"]
    assert (args["start"], args["end"]) == ("17:00", "19:00") and args["on_date"] == (date.today() + timedelta(1)).isoformat()


def test_coach_rule_changes_the_plan(full):
    *_, result = coach_graph.stream("I can't study before 8am")
    plan = Session.get(Plan, result["plan_id"])
    assert plan and all(b.start >= 8 * 60 for b in plan.blocks)


def test_coach_does_not_offer_a_plan_that_changes_nothing(full):
    store.apply_plan(store.proposed_plan())
    Session.commit()
    *_, result = coach_graph.stream("I can't study before 4am")
    assert result["plan_id"] is None and "no sessions move" in result["text"]


def test_coach_with_a_model_runs_tools_and_answers(full, monkeypatch):
    replies = iter([AIMessage("", tool_calls=[{"name": "get_progress", "args": {}, "id": "1"}]), AIMessage("You are on track.")])
    seen = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "with_tools", lambda messages, tools: (seen.append(messages), next(replies))[1])
    *_, result = coach_graph.stream("Am I ready?")
    assert result["text"] == "You are on track." and result["model"] != "rules"
    assert "ready now" in seen[1][-1].content  # the tool result reached the model


def test_coach_stops_a_model_that_never_answers(full, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "with_tools", lambda m, tools: AIMessage(
        "" if tools else "Here is what I found.", tool_calls=[{"name": "get_progress", "args": {}, "id": str(len(m))}] if tools else []))
    *_, result = coach_graph.stream("Loop")
    assert result["text"] == "Here is what I found."


def test_failed_model_call_falls_back(full, monkeypatch):
    class Broken:
        def invoke(self, *_):
            raise RuntimeError("quota")
    monkeypatch.setattr(llm.config, "GEMINI_API_KEY", "x")
    monkeypatch.setattr(llm, "chat_model", lambda name=None: Broken())
    assert llm.write("hi") is None
    assert planner_graph.run("Try")["note"]


def test_gemini_accepts_the_tools_and_schemas(monkeypatch):
    """Builds the real client objects, which converts every schema, without sending anything."""
    from app.services.study import DeckDraft, QuizDraft, SyllabusDraft
    monkeypatch.setattr(llm.config, "GEMINI_API_KEY", "test")
    llm.chat_model.cache_clear()
    model = llm.chat_model()
    assert model.bind_tools(coach_graph.TOOLS)
    for schema in (SyllabusDraft, QuizDraft, DeckDraft):
        assert model.with_structured_output(schema)
    llm.chat_model.cache_clear()
