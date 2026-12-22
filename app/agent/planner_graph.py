"""
The planning agent, as a LangGraph graph.

    observe -> recall -> decide -+-> (nothing to do) -> END
                                 +-> prioritise -> schedule -> check -+-> explain -> save -> END
                                          ^                           |
                                          +------- adjust <-----------+

`check` is an independent validator. When work does not fit, `adjust` picks the
next compromise and the graph loops back, so the plan improves over several
attempts instead of failing on the first.
"""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app import config
from app.agent import llm
from app.db import Session
from app.models import AgentRun, Block, Memory, Plan, Quiz
from app.planner import core
from app.planner.reflect import build_effects
from app.services import store

MAX_ATTEMPTS = 3


class State(TypedDict, total=False):
    trigger: str
    force: bool
    signals: list[dict]
    memories: list[dict]
    effects: Any
    world: dict
    now: int
    fixed: list
    drafted: list
    unplaced: dict
    issues: list[dict]
    triage: int
    attempt: int
    replan: bool
    note: str
    plan_id: int | None
    changes: list[dict]
    step: dict


def _step(title: str, detail: str, items: list[str] | None = None) -> dict:
    return {"title": title, "detail": detail, "items": items or []}


def observe(state: State) -> State:
    """Look at what happened since the last plan."""
    store.sweep_missed()
    today, plan = date.today(), store.active_plan()
    since = plan.created_at if plan else None
    recent = store.blocks(today - timedelta(days=7), today)
    signals = []
    if not plan:
        signals.append({"code": "no_plan", "text": "There is no plan yet"})
    else:
        missed = [b for b in recent if b.status == "missed" and (b.plan_id == plan.id or b.pinned)]
        if missed:
            signals.append({"code": "missed", "text": f"{len(missed)} missed since the last plan",
                            "topics": [b.topic.name for b in missed]})
        for q in Session.scalars(select(Quiz).where(Quiz.score.is_not(None), Quiz.created_at >= since)):
            if q.score < 0.6:
                signals.append({"code": "low_quiz", "text": f"{q.topic.name}: scored {q.score:.0%} in a quiz"})
            elif q.score >= 0.85:
                signals.append({"code": "strong_quiz", "text": f"{q.topic.name}: scored {q.score:.0%} in a quiz"})
        for b in recent:
            if b.status == "done" and b.day >= since.date() and b.actual_minutes > b.minutes * 1.4:
                signals.append({"code": "slow", "text": f"{b.topic.name} took {b.actual_minutes} of {b.minutes} planned minutes"})
    text = "; ".join(s["text"] for s in signals[:3]) or "Everything is going to plan"
    return {"signals": signals, "world": store.core_state(), "now": store.now_minutes() + 5, "attempt": 0,
            "triage": 0, "step": _step("Looked at your progress", text, [s["text"] for s in signals])}


def recall(state: State) -> State:
    """Update patterns from behaviour, then load everything remembered."""
    store.learn_patterns()
    Session.commit()
    memories = store.memory_dicts()
    me = store.student()
    effects = build_effects(memories, me.max_block, me.load)
    useful = [m for m in memories if m["effect"]]
    return {"memories": memories, "effects": effects,
            "step": _step("Recalled what it knows about you",
                          f"{len(useful)} of {len(memories)} memories affect this plan" if memories
                          else "Nothing remembered yet", [m["text"] for m in useful])}


def decide(state: State) -> State:
    """Is a new plan worth the disruption?"""
    matters = [s for s in state["signals"] if s["code"] != "strong_quiz"]
    go = bool(state.get("force") or matters)
    return {"replan": go, "step": _step("Decided whether to replan",
                                        "A new plan is needed" if go else "The current plan still fits, so it stays")}


def prioritise(state: State) -> State:
    """Work out how tight time is and which subjects need it most."""
    w, today, effects = state["world"], date.today(), state["effects"]
    decision = {}
    if effects.weak:
        effects, decision = core.settle_weak_hours(w["subjects"], w["topics"], w["windows"], effects, today)
    pressure = core.subject_pressure(w["subjects"], w["topics"], w["windows"], effects, today)
    names = {s.id: s.name for s in w["subjects"]}
    ranked = sorted((s for s in w["subjects"] if s.exam_date > today),
                    key=lambda s: -(3 / max((s.exam_date - today).days, 1) ** 0.5 + 2 * pressure[s.id]))
    items = [f"{names[s.id]}: exam in {(s.exam_date - today).days} days, "
             f"work fills {pressure[s.id]:.0%} of free time" for s in ranked]
    if decision:
        items.append("Hours you usually skip stay free" if decision["kept_free"]
                     else "Hours you usually skip are needed this time")
    return {"effects": effects, "step": _step("Ranked your subjects",
                                              f"{ranked[0].name} comes first" if ranked else "No upcoming exams", items)}


def schedule(state: State) -> State:
    w, today = state["world"], date.today()
    # Sessions moved by hand, or already under way, stay where they are.
    keep = [b for b in store.blocks(today, statuses=("planned",))
            if b.pinned or (b.day == today and b.start < state["now"])]
    effects = state["effects"]
    topics = [replace(t) for t in w["topics"]]
    if keep:
        busy = [{"date": b.day.isoformat(), "start": max(0, b.start - core.BREAK), "end": b.end + core.BREAK}
                for b in keep]
        effects = replace(effects, avoid=effects.avoid + busy)
        by_id = {t.id: t for t in topics}
        for b in keep:
            t = by_id[b.topic_id]
            if b.kind != "review":
                t.mastery, _ = core.after_session(t, b.minutes, 4, b.kind, today, effects.pace.get(t.subject_id, 1.0))
    drafted, unplaced = core.schedule(w["subjects"], topics, w["windows"], effects, today,
                                      state["now"], state["triage"])
    days = len({b.day for b in drafted})
    return {"drafted": drafted, "unplaced": unplaced, "fixed": [b.id for b in keep], "attempt": state["attempt"] + 1,
            "step": _step(f"Drafted a timetable{'' if not state['triage'] else ' again'}",
                          f"{len(drafted)} sessions over {days} days",
                          [f"Kept {len(keep)} sessions you placed yourself or already started"] if keep else [])}


def check(state: State) -> State:
    w = state["world"]
    issues = core.validate(state["drafted"], w["subjects"], w["topics"], w["windows"], state["effects"],
                           date.today(), state["now"], state["unplaced"])
    errors = [i for i in issues if i["level"] == "error"]
    if errors:  # A broken rule is a bug, never something to show as a plan.
        raise RuntimeError("Plan failed validation: " + errors[0]["text"])
    return {"issues": issues, "step": _step("Checked the timetable", issues[0]["text"] if issues else
                                            "No clashes, all before exams, everything fits",
                                            ["No overlaps", "Inside your free time", "Finished before each exam",
                                             "Prerequisites come first"])}


def adjust(state: State) -> State:
    level = state["triage"] + 1
    text = {1: "Using all your free time and shortening lower-value topics",
            2: "Shortening lower-value topics further"}[level]
    return {"triage": level, "step": _step("Made a compromise", text)}


NOTE_PROMPT = """You are the planning agent inside a student's study planner. A new timetable has just been made.
Write a note to the student: 2 or 3 short sentences, plain words, no greeting, no lists, no exclamation marks.
Say what changed and the single most important reason. If work does not fit, say so plainly.
Use only the facts below. Do not invent numbers.

Student: {name}
Why this ran: {trigger}
What was noticed: {signals}
What is remembered: {memories}
Subjects: {subjects}
First sessions: {first}
Problems: {issues}
"""


def explain(state: State) -> State:
    w, today = state["world"], date.today()
    names = {t.id: t.name for t in w["topics"]}
    first = [f"{names[b.topic_id]} ({b.kind}) {store.day_name(b.day)} at {store.clock(b.start)}"
             for b in state["drafted"][:3]]
    signals = [s["text"] for s in state["signals"]]
    note = llm.write(NOTE_PROMPT.format(
        name=store.student().name or "the student", trigger=state["trigger"], signals=signals or "nothing new",
        memories=[m["text"] for m in state["memories"] if m["effect"]] or "nothing",
        subjects=[f"{s.name}, exam {s.exam_date}" for s in w["subjects"] if s.exam_date > today],
        first=first, issues=[i["text"] for i in state["issues"]] or "none"))
    by = "Gemini"
    if not note:
        by = "a template"
        parts = []
        missed = next((s for s in state["signals"] if s["code"] == "missed"), None)
        low = next((s for s in state["signals"] if s["code"] == "low_quiz"), None)
        if any(m["text"] == state["trigger"] and m["source"] == "you" for m in state["memories"]):
            parts.append(f"The plan now follows what you said: \u201c{state['trigger'].rstrip('.')}\u201d.")
        elif missed:
            named = list(dict.fromkeys(missed["topics"]))
            parts.append(f"You missed {len(missed['topics'])} session{'s' if len(missed['topics']) > 1 else ''}, "
                         f"so {named[0]}{' and others move' if len(named) > 1 else ' moves'} to a new time.")
        if low and len(parts) < 2:
            parts.append(f"{low['text']}, so it gets more time this week.")
        if first:
            parts.append(f"Start with {first[0].replace(' (learn)', '').replace(' (review)', ' (a quick review)')}.")
        if state["issues"]:
            parts.append(state["issues"][0]["text"] + ".")
        elif state["triage"]:
            parts.append("Time is tight, so a few easier topics are shorter than usual.")
        else:
            parts.append("Everything fits before your exams.")
        note = " ".join(parts)
    return {"note": note, "step": _step("Wrote you a note", f"Written by {by}")}


def save(state: State) -> State:
    today = date.today()
    pending = store.proposed_plan()
    if pending:
        store.decline_plan(pending)
    old = [b for b in store.blocks(today, statuses=("planned",)) if b.id not in state["fixed"]]
    changes = [{"change": c["change"], "topic_id": (c["to"] or c["from"]).topic_id,
                "kind": (c["to"] or c["from"]).kind,
                "from": [c["from"].day.isoformat(), c["from"].start, c["from"].minutes] if c["from"] else None,
                "to": [c["to"].day.isoformat(), c["to"].start, c["to"].minutes] if c["to"] else None}
               for c in core.diff([store.to_core_block(b) for b in old], state["drafted"])]
    used = [m["id"] for m in state["memories"] if m["effect"]]
    plan = Plan(trigger=state["trigger"][:200], note=state["note"], changes=changes, issues=state["issues"],
                memory_ids=used)
    Session.add(plan)
    Session.flush()
    for b in state["drafted"]:
        Session.add(Block(plan_id=plan.id, topic_id=b.topic_id, day=b.day, start=b.start, minutes=b.minutes,
                          kind=b.kind, why=b.why, status="proposed"))
    Session.flush()
    Session.refresh(plan)
    for m in Session.scalars(select(Memory).where(Memory.id.in_(used))):
        m.uses, m.last_used = m.uses + 1, plan.created_at
    first = store.active_plan() is None
    applied = first or not changes or store.student().replan_mode == "auto"
    if applied:
        store.apply_plan(plan)
    Session.commit()
    n = {k: sum(c["change"] == k for c in changes) for k in ("moved", "added", "removed")}
    return {"plan_id": plan.id, "changes": changes,
            "step": _step("Saved the plan" if applied else "Ready for your approval", "Your sessions stay as they are"
                          if not changes else f"{n['moved']} moved, {n['added']} added, {n['removed']} removed")}


def after_decide(state: State) -> str:
    return "prioritise" if state["replan"] else END


def after_check(state: State) -> str:
    return "adjust" if state["issues"] and state["attempt"] < MAX_ATTEMPTS else "explain"


def build():
    g = StateGraph(State)
    for name, fn in [("observe", observe), ("recall", recall), ("decide", decide), ("prioritise", prioritise),
                     ("schedule", schedule), ("check", check), ("adjust", adjust), ("explain", explain),
                     ("save", save)]:
        g.add_node(name, fn)
    g.add_edge(START, "observe")
    g.add_edge("observe", "recall")
    g.add_edge("recall", "decide")
    g.add_conditional_edges("decide", after_decide, ["prioritise", END])
    g.add_edge("prioritise", "schedule")
    g.add_edge("schedule", "check")
    g.add_conditional_edges("check", after_check, ["adjust", "explain"])
    g.add_edge("adjust", "schedule")
    g.add_edge("explain", "save")
    g.add_edge("save", END)
    return g.compile()


GRAPH = build()


def stream(trigger: str, force: bool = True):
    """Run the graph, yielding each step as it finishes, then a final result."""
    steps, plan_id, began, last = [], None, time.perf_counter(), time.perf_counter()
    replanned = False
    try:
        for update in GRAPH.stream({"trigger": trigger, "force": force}, stream_mode="updates"):
            for node, values in update.items():
                now = time.perf_counter()
                step = values["step"] | {"node": node, "ms": round((now - last) * 1000)}
                last = now
                steps.append(step)
                plan_id = values.get("plan_id", plan_id)
                replanned = values.get("replan", replanned)
                yield {"event": "step", "step": step}
    except Exception:
        Session.rollback()
        raise
    plan = Session.get(Plan, plan_id) if plan_id else None
    outcome = "No change needed" if not plan else steps[-1]["detail"]
    Session.add(AgentRun(graph="planner", trigger=trigger[:200], outcome=outcome, steps=steps,
                         ms=round((time.perf_counter() - began) * 1000),
                         model=config.GEMINI_MODEL if llm.available() else "rules"))
    Session.commit()
    yield {"event": "result", "plan_id": plan_id, "status": plan.status if plan else None,
           "note": plan.note if plan else "Your plan still fits. Nothing needs to move.", "outcome": outcome, "changes": len(plan.changes) if plan else 0}


def run(trigger: str, force: bool = True) -> dict:
    result = {}
    for event in stream(trigger, force):
        result = event
    return result
