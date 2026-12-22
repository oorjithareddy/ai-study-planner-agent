"""
Does replanning help? A test with simulated students.

Each simulated student has hidden habits the planner cannot see: a real pace for
each subject, a chance of turning up at each time of day, trouble with long
sessions, and random days lost. Four planners face the same student and the
same luck:

  fixed      one plan made on day one and never changed
  catchup    no planner: work through topics in order, repeating what was missed
  replan     a new plan every night from progress so far, without memory
  memory     the same, plus what `reflect` learns about the student

Two results are measured. Completion is the share of required study work finished
before the exams. Readiness is how much of the syllabus is still remembered on exam
day, weighted by subject, using the same forgetting curve as the planner. Because
the planner and the students share that curve, readiness is the friendlier test.
The language model is not involved, so these numbers measure the planner only.

    python -m simulation.simulate --students 200
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path

from app.planner import core
from app.planner.reflect import Session, build_effects, reflect

START = date(2026, 1, 5)
ARMS = ("fixed", "catchup", "replan", "memory")
METRICS = ("completion", "readiness")
OUT = Path(__file__).resolve().parent / "results.json"


def make_student(seed: int) -> dict:
    r = random.Random(seed)
    subjects, topics, tid = [], [], 1
    for sid in range(1, 5):
        subjects.append(core.Subject(sid, f"Subject {sid}", START + timedelta(r.randint(16, 26)),
                                     r.choice([1.0, 1.0, 1.25])))
        previous = None
        for pos in range(r.randint(6, 11)):
            topics.append(core.Topic(tid, sid, f"Topic {tid}", r.choice([60, 75, 90, 120]),
                                     r.randint(2, 5), prereq_id=previous if r.random() < 0.4 else None,
                                     position=pos))
            previous, tid = tid, tid + 1
    windows = []
    for wd in range(7):
        if wd < 5:
            windows += [core.Window(wd, 6 * 60 + 30, 8 * 60), core.Window(wd, 17 * 60 + 30, 22 * 60 + 30)]
        else:
            windows += [core.Window(wd, 9 * 60, 12 * 60), core.Window(wd, 14 * 60, 17 * 60),
                        core.Window(wd, 19 * 60, 22 * 60)]
    return {
        "subjects": subjects, "topics": topics, "windows": windows,
        "pace": {s.id: r.uniform(0.8, 1.5) for s in subjects},
        "attend": {part: r.uniform(0.3, 0.95) for part in core.DAYPARTS},
        "long_penalty": r.uniform(0.0, 0.35),
        "lost_days": {START + timedelta(i) for i in range(28) if r.random() < 0.10},
        "seed": seed,
    }


def catch_up(topics, windows, subjects, day) -> list[core.Block]:
    """A sensible student with a to-do list: next unfinished topic, 50 minutes at a time."""
    exam = {s.id: s.exam_date for s in subjects}
    queue = [t for t in topics if core.minutes_needed(t) and exam[t.subject_id] > day]
    queue.sort(key=lambda t: (t.position, t.subject_id))
    left = {t.id: core.minutes_needed(t) for t in queue}
    blocks = []
    for a, b in core.free_spans(day, windows, core.Effects()):
        while queue and b - a >= core.MIN_BLOCK:
            t = queue[0]
            m = max(core.MIN_BLOCK, min(50, left[t.id], b - a))
            blocks.append(core.Block(t.id, t.subject_id, day, a, m))
            left[t.id] -= m
            if left[t.id] <= 0:
                queue.pop(0)
            a += m + core.BREAK
    return blocks


def run(student: dict, arm: str) -> tuple[float, float]:
    topics = deepcopy(student["topics"])
    by_id = {t.id: t for t in topics}
    subjects, windows = student["subjects"], student["windows"]
    names = {s.id: s.name for s in subjects}
    true_need = {t.id: t.est_minutes * student["pace"][t.subject_id] for t in topics}
    worked = {t.id: 0.0 for t in topics}
    log: list[Session] = []
    plan, _ = core.schedule(subjects, topics, windows, core.Effects(), START)

    for i in range((max(s.exam_date for s in subjects) - START).days):
        day = START + timedelta(i)
        if arm == "catchup":
            plan = catch_up(topics, windows, subjects, day)
        elif arm != "fixed" and i:
            effects = core.Effects()
            if arm == "memory":
                effects = build_effects([m | {"source": "noticed"} for m in reflect(log, names)])
                effects, _ = core.settle_weak_hours(subjects, topics, windows, effects, day)
            plan, unplaced = core.schedule(subjects, topics, windows, effects, day)
            if unplaced:
                plan, unplaced = core.schedule(subjects, topics, windows, effects, day, triage=1)
        for b in (b for b in plan if b.day == day):
            # Luck depends on the day and hour, not on the planner, so arms are comparable.
            luck = random.Random(f"{student['seed']}-{day}-{b.start // 30}").random()
            chance = student["attend"][core.daypart(b.start)]
            if b.minutes > 40:
                chance -= student["long_penalty"]
            done = day not in student["lost_days"] and luck < chance
            t = by_id[b.topic_id]
            pace = student["pace"][b.subject_id]
            if done and b.kind == "learn":
                worked[t.id] += b.minutes
                # The student sees honest progress: a slow subject moves less per minute.
                t.mastery = min(0.9, core.TARGET * worked[t.id] / true_need[t.id])
                t.last_studied = day
            elif done:
                t.mastery, t.stability = core.after_session(t, b.minutes, 4, "review", day)
                t.last_studied = day
            log.append(Session(b.subject_id, b.start, b.minutes,
                               round(b.minutes * pace) if done else 0, done, b.kind))

    total = sum(t.est_minutes for t in topics)
    completion = sum(t.est_minutes * min(1.0, worked[t.id] / true_need[t.id]) for t in topics) / total
    exam = {s.id: s for s in subjects}
    weight = sum(exam[t.subject_id].weight for t in topics)
    readiness = sum(core.current_mastery(t, exam[t.subject_id].exam_date) * exam[t.subject_id].weight
                    for t in topics) / weight
    return completion, readiness


def simulate(students: int = 200, seed: int = 1) -> dict:
    rows = {m: {arm: [] for arm in ARMS} for m in METRICS}
    for i in range(students):
        student = make_student(seed * 100_000 + i)
        for arm in ARMS:
            for metric, value in zip(METRICS, run(student, arm)):
                rows[metric][arm].append(value)

    def lift(data: dict, other: str) -> dict:
        gaps = [x - y for x, y in zip(data["memory"], data[other])]
        se = statistics.stdev(gaps) / math.sqrt(len(gaps))
        base, mean = statistics.mean(data[other]), statistics.mean(gaps)
        return {"points": round(mean * 100, 1), "relative": round(mean / base * 100, 1),
                "ci": [round((mean - 1.96 * se) / base * 100, 1), round((mean + 1.96 * se) / base * 100, 1)],
                "better": round(sum(g > 0.001 for g in gaps) / len(gaps) * 100)}

    return {"students": students, "seed": seed} | {
        m: {"mean": {arm: round(statistics.mean(v) * 100, 1) for arm, v in rows[m].items()},
            "lift": {other: lift(rows[m], other) for other in ARMS[:-1]},
            "values": {arm: [round(x * 100, 1) for x in v] for arm, v in rows[m].items()}}
        for m in METRICS}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--students", type=int, default=200)
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    result = simulate(a.students, a.seed)
    OUT.write_text(json.dumps(result))
    print(f"{a.students} simulated students, seed {a.seed}")
    for m in METRICS:
        print(f"\n{m.capitalize()}")
        for arm in ARMS:
            print(f"  {arm:8} {result[m]['mean'][arm]:5.1f}%")
        for other, l in result[m]["lift"].items():
            print(f"  memory vs {other:8} {l['relative']:+6.1f}% (95% CI {l['ci'][0]:+.1f} to {l['ci'][1]:+.1f}), "
                  f"{l['points']:+.1f} points, better for {l['better']}% of students")
