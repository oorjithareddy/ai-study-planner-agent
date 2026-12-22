"""The scheduling engine and pattern detection."""

import random
from datetime import date, timedelta

import pytest

from app.planner import core
from app.planner.reflect import Session, build_effects, reflect

TODAY = date(2026, 3, 2)  # a Monday
EVENINGS = [core.Window(d, 17 * 60, 21 * 60) for d in range(7)]


def world(topics=4, minutes=90, days=14, **extra):
    s = [core.Subject(1, "Maths", TODAY + timedelta(days))]
    return s, [core.Topic(i, 1, f"T{i}", minutes, position=i, **extra) for i in range(1, topics + 1)]


def test_everything_fits_and_passes_the_check():
    s, t = world()
    blocks, left = core.schedule(s, t, EVENINGS, core.Effects(), TODAY)
    assert blocks and not left
    assert core.validate(blocks, s, t, EVENINGS, core.Effects(), TODAY, unplaced=left) == []


@pytest.mark.parametrize("seed", range(300))
def test_random_plans_never_break_a_rule(seed):
    r = random.Random(seed)
    subjects = [core.Subject(i, f"S{i}", TODAY + timedelta(r.randint(1, 30)), r.choice([1, 1.25])) for i in range(1, 5)]
    topics, tid = [], 0
    for s in subjects:
        for pos in range(r.randint(1, 8)):
            tid += 1
            topics.append(core.Topic(tid, s.id, f"T{tid}", r.randint(20, 300), r.randint(1, 5), r.random(),
                                     TODAY - timedelta(r.randint(0, 20)) if r.random() < .6 else None, r.uniform(2, 20),
                                     tid - 1 if pos and r.random() < .5 else None, pos))
    windows = []
    for d in range(7):
        a = r.randint(5, 12) * 60
        windows += [core.Window(d, a, a + r.randint(20, 200)), core.Window(d, 17 * 60, 17 * 60 + r.randint(20, 300))]
    effects = core.Effects(pace={1: 1.4}, avoid=[{"start": 1140, "end": 1200, "weekdays": [1, 3]}],
                           best=r.choice([None, "evening"]), max_block=r.choice([25, 50, 90]), load=r.uniform(.5, 1))
    for triage in range(3):
        blocks, left = core.schedule(subjects, topics, windows, effects, TODAY, now=r.randint(0, 1300), triage=triage)
        issues = core.validate(blocks, subjects, topics, windows, effects, TODAY, 0, left)
        assert not [i for i in issues if i["level"] == "error"], issues
        assert all(b.minutes >= core.MIN_BLOCK for b in blocks)


def test_prerequisite_comes_first():
    s, t = world(2)
    t[0].prereq_id = 2
    blocks, _ = core.schedule(s, t, EVENINGS, core.Effects(), TODAY)
    first = {b.topic_id: (b.day, b.start) for b in reversed(blocks) if b.kind == "learn"}
    assert first[2] < first[1]


def test_check_catches_a_clash_and_a_late_session():
    s, t = world()
    bad = [core.Block(1, 1, TODAY, 1020, 50), core.Block(2, 1, TODAY, 1040, 50), core.Block(3, 1, s[0].exam_date, 1020, 30)]
    codes = {i["code"] for i in core.validate(bad, s, t, EVENINGS, core.Effects(), TODAY)}
    assert {"overlap", "after_exam"} <= codes


def test_too_much_work_is_reported_and_triage_helps():
    s, t = world(topics=12, minutes=240, days=5)
    _, left = core.schedule(s, t, EVENINGS, core.Effects(), TODAY)
    _, less = core.schedule(s, t, EVENINGS, core.Effects(), TODAY, triage=2)
    assert left and sum(less.values()) < sum(left.values())


def test_free_time_rules():
    e = core.Effects(avoid=[{"start": 1080, "end": 1140}, {"start": 0, "end": 1440, "date": "2026-03-03"}])
    assert core.free_spans(TODAY, EVENINGS, e) == [(1020, 1080), (1140, 1260)]
    assert core.free_spans(TODAY + timedelta(1), EVENINGS, e) == []


def test_weak_hours_are_used_only_when_needed():
    weak = core.Effects(weak={"start": 1200, "end": 1260})
    s, t = world(2)
    assert core.settle_weak_hours(s, t, EVENINGS, weak, TODAY)[1]["kept_free"]
    s, t = world(12, 240, 5)
    assert not core.settle_weak_hours(s, t, EVENINGS, weak, TODAY)[1]["kept_free"]


def test_mastery_moves_the_right_way():
    t = core.Topic(1, 1, "T", 100, mastery=0.5)
    assert core.after_quiz(t, 1.0)[0] > 0.5 > core.after_quiz(t, 0.0)[0]
    assert core.after_session(t, 50, 5, "learn", TODAY)[0] > core.after_session(t, 50, 1, "learn", TODAY)[0] > 0.5
    t.last_studied = TODAY
    assert core.current_mastery(t, TODAY + timedelta(20)) < core.current_mastery(t, TODAY + timedelta(5)) < 0.5


def test_reflect_needs_evidence_then_finds_patterns():
    assert reflect([Session(1, 1080, 50, 90, True)] * 2, {1: "Maths"}) == []
    past = [Session(1, 420, 50, 70, True)] * 8 + [Session(1, 1290, 30, 0, False)] * 6
    found = {f["key"]: f for f in reflect(past, {1: "Maths"})}
    assert found["pace:1"]["effect"]["factor"] == 1.4
    assert found["best_time"]["effect"]["daypart"] == "morning"
    assert found["weak_time"]["effect"]["start"] == 21 * 60


def test_what_the_student_says_beats_what_was_noticed():
    noticed = {"source": "noticed", "effect": {"type": "best", "daypart": "morning"}}
    said = {"source": "you", "effect": {"type": "best", "daypart": "late night"}}
    weak = {"source": "noticed", "effect": {"type": "weak", "start": 1260, "end": 1440}}
    e = build_effects([noticed, weak, said])
    assert e.best == "late night" and e.weak is None
