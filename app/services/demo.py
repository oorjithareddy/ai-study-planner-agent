"""Sample data: a made-up final-year semester with two weeks of history."""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from app.agent import planner_graph
from app.db import Base, Session
from app.models import (Availability, Block, Memory, Plan, Quiz, Student, Subject, Topic)
from app.planner import core
from app.services import store, study

# name, minutes, difficulty, mastery two weeks ago, builds on
SUBJECTS = [
    ("Signals and Systems", "EAC301", "sky", 13, 1.0, [
        ("Unit 1", "Signal types and operations", 60, 2, 0.70, None),
        ("Unit 1", "Convolution and LTI systems", 120, 4, 0.45, "Signal types and operations"),
        ("Unit 2", "Fourier series", 90, 3, 0.25, None),
        ("Unit 2", "Fourier transform", 120, 4, 0.05, "Fourier series"),
        ("Unit 3", "Laplace transform", 120, 4, 0.0, "Fourier transform"),
        ("Unit 3", "Sampling theorem", 75, 3, 0.0, "Fourier transform"),
        ("Unit 4", "Z-transform", 105, 4, 0.0, "Laplace transform")]),
    ("Database Systems", "CSE311", "mint", 17, 1.0, [
        ("Unit 1", "ER modelling", 60, 2, 0.75, None),
        ("Unit 1", "SQL joins and subqueries", 90, 3, 0.60, None),
        ("Unit 2", "Normalisation", 90, 4, 0.15, "ER modelling"),
        ("Unit 3", "Indexing and B+ trees", 90, 4, 0.0, None),
        ("Unit 4", "Transactions and concurrency", 120, 4, 0.0, None),
        ("Unit 4", "Query optimisation", 75, 3, 0.0, "Indexing and B+ trees")]),
    ("Embedded Systems", "EAC312", "orange", 21, 1.0, [
        ("Unit 1", "ARM Cortex-M architecture", 90, 3, 0.55, None),
        ("Unit 1", "GPIO and timers", 60, 2, 0.60, None),
        ("Unit 2", "Interrupts and exceptions", 90, 4, 0.10, "ARM Cortex-M architecture"),
        ("Unit 2", "I2C, SPI and UART", 90, 3, 0.05, None),
        ("Unit 3", "RTOS task scheduling", 120, 5, 0.0, "Interrupts and exceptions"),
        ("Unit 4", "Low-power design", 60, 2, 0.0, None)]),
    ("Machine Learning", "CSE321", "pink", 25, 1.25, [
        ("Unit 1", "Linear and logistic regression", 90, 3, 0.55, None),
        ("Unit 1", "Gradient descent", 75, 3, 0.35, None),
        ("Unit 2", "Bias, variance and regularisation", 75, 3, 0.10, "Linear and logistic regression"),
        ("Unit 2", "Decision trees and ensembles", 90, 3, 0.0, None),
        ("Unit 3", "Support vector machines", 105, 5, 0.0, "Linear and logistic regression"),
        ("Unit 4", "Neural networks and backpropagation", 135, 5, 0.0, "Gradient descent"),
        ("Unit 4", "Clustering and PCA", 90, 4, 0.0, None)]),
]
WEEKDAY_HOURS = [(6 * 60 + 30, 8 * 60), (17 * 60 + 30, 19 * 60 + 30), (20 * 60 + 30, 22 * 60 + 30)]
WEEKEND_HOURS = [(9 * 60, 12 * 60), (15 * 60, 18 * 60), (21 * 60, 22 * 60 + 30)]
SHOWS_UP = {"morning": 0.95, "afternoon": 0.8, "evening": 0.78, "late night": 0.2}
PACE = {"Machine Learning": 1.3, "Signals and Systems": 1.2, "Database Systems": 0.95, "Embedded Systems": 1.05}


def clear() -> None:
    Session.rollback()
    Session.query(Topic).update({Topic.prereq_id: None})
    for table in reversed(Base.metadata.sorted_tables):
        Session.execute(table.delete())
    Session.commit()


def load(seed: int = 7) -> None:
    clear()
    r = random.Random(seed)
    today, now = date.today(), store.now_minutes()
    Session.add(Student(name="Oorjitha", is_demo=True))
    for wd in range(7):
        for a, b in WEEKDAY_HOURS if wd < 5 else WEEKEND_HOURS:
            Session.add(Availability(weekday=wd, start=a, end=b))
    for name, code, color, days, weight, rows in SUBJECTS:
        s = Subject(name=name, code=code, color=color, exam_date=today + timedelta(days), weight=weight)
        Session.add(s)
        made = {}
        for i, (unit, title, minutes, hard, mastery, needs) in enumerate(rows):
            t = Topic(name=title, unit=unit, est_minutes=round(minutes * 2.6 / 10) * 10, difficulty=hard, mastery=mastery, position=i,
                      last_studied=today - timedelta(18) if mastery else None)
            s.topics.append(t)
            Session.flush()
            t.prereq_id = made[needs].id if needs else None
            made[title] = t
    Session.commit()

    # Two weeks of history: a plan made on day -14 and another on day -4.
    for start_gap, stop_gap in ((14, 4), (4, 0)):
        start = today - timedelta(start_gap)
        state = store.core_state()
        drafted, _ = core.schedule(state["subjects"], state["topics"], state["windows"], core.Effects(), start)
        old = store.active_plan()
        if old:
            old.status = "archived"
        plan = Plan(status="active", trigger="First plan" if start_gap == 14 else "Weekly refresh",
                    note="", created_at=datetime.combine(start, time(6, 0)))
        Session.add(plan)
        Session.flush()
        for d in drafted:
            past = d.day < today or (d.day == today and d.end < now)
            if d.day >= today - timedelta(stop_gap) and stop_gap:
                continue
            b = Block(plan_id=plan.id, topic_id=d.topic_id, day=d.day, start=d.start, minutes=d.minutes,
                      kind=d.kind, why=d.why)
            Session.add(b)
            Session.flush()
            if not past:
                continue
            chance = SHOWS_UP[core.daypart(d.start)]
            if d.day == today or r.random() < chance:
                t, pace = b.topic, PACE[b.topic.subject.name]
                b.status, b.confidence = "done", r.choice([3, 3, 4, 4, 5] if t.difficulty < 4 else [2, 3, 3, 4])
                b.actual_minutes = max(15, round(d.minutes * pace * r.uniform(0.92, 1.1)))
                t.mastery, t.stability = core.after_session(store.to_core_topic(t), d.minutes, b.confidence,
                                                            d.kind, d.day)
                t.last_studied = d.day
            else:
                b.status = "missed"
        Session.commit()

    by_name = {t.name: t for t in store.topics()}
    for name, gap, score in [("ER modelling", 11, 1.0), ("SQL joins and subqueries", 9, 0.75),
                             ("Convolution and LTI systems", 6, 0.5), ("Normalisation", 2, 0.5)]:
        t = by_name[name]
        items = study.bank().get(name, {}).get("quiz", [])
        Session.add(Quiz(topic=t, items=items, answers=[], score=score, source="bank",
                         created_at=datetime.combine(today - timedelta(gap), time(19, 0))))
        t.mastery, t.stability = core.after_quiz(store.to_core_topic(t), score)
    for name in ("Convolution and LTI systems", "Normalisation", "Gradient descent", "Fourier transform"):
        study.make_cards(by_name[name])
    Session.add_all([
        Memory(kind="rule", source="you", text="Keep Sunday nights free for family calls.",
               effect={"type": "avoid", "start": 21 * 60, "end": 24 * 60, "weekdays": [6]}),
        Memory(kind="note", source="you", text="I understand better with a worked example before the theory."),
    ])
    Session.commit()
    planner_graph.run("Weekly check-in")
