"""
The scheduling engine.

The language model never writes the timetable. It can suggest topics, explain a
plan and turn "I can't focus after 9pm" into a rule, but the timetable itself is
produced here and checked in `validate`, so a plan can always be trusted to
respect the student's free time, exam dates and prerequisites.

Times are minutes from midnight. Dates are `datetime.date`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

TARGET = 0.8            # mastery at which a topic counts as learned
MIN_BLOCK = 20          # shortest session worth scheduling
BREAK = 10              # gap between sessions
REVIEW_MINUTES = 20
REVIEW_GAPS = (2, 5, 11)  # days after learning
HORIZON = 35            # never plan further ahead than this

DAYPARTS = {
    "morning": (5 * 60, 12 * 60),
    "afternoon": (12 * 60, 17 * 60),
    "evening": (17 * 60, 21 * 60),
    "late night": (21 * 60, 24 * 60),
}


def daypart(minute: int) -> str:
    for name, (start, end) in DAYPARTS.items():
        if start <= minute < end:
            return name
    return "late night"


@dataclass
class Subject:
    id: int
    name: str
    exam_date: date
    weight: float = 1.0


@dataclass
class Topic:
    id: int
    subject_id: int
    name: str
    est_minutes: int = 90
    difficulty: int = 3
    mastery: float = 0.0
    last_studied: date | None = None
    stability: float = 4.0
    prereq_id: int | None = None
    position: int = 0


@dataclass
class Window:
    weekday: int
    start: int
    end: int


@dataclass
class Effects:
    """What the agent's memory changes about a plan."""

    pace: dict[int, float] = field(default_factory=dict)   # subject_id -> factor
    boost: dict[int, float] = field(default_factory=dict)  # subject_id -> factor
    avoid: list[dict] = field(default_factory=list)        # start, end, weekdays, date
    best: str | None = None                                # daypart name
    max_block: int = 50
    load: float = 0.85                                     # share of free time to fill
    weak: dict | None = None                               # hours that rarely work out


@dataclass
class Block:
    topic_id: int
    subject_id: int
    day: date
    start: int
    minutes: int
    kind: str = "learn"
    why: dict = field(default_factory=dict)

    @property
    def end(self) -> int:
        return self.start + self.minutes


# ------------------------------------------------------------------ learning

def retention(topic: Topic, today: date) -> float:
    """Share of a topic still remembered, using an exponential forgetting curve."""
    if topic.last_studied is None:
        return 1.0
    days = max(0, (today - topic.last_studied).days)
    return math.exp(-days / max(topic.stability * 4, 1))


def current_mastery(topic: Topic, today: date) -> float:
    return topic.mastery * retention(topic, today)


def minutes_needed(topic: Topic, pace: float = 1.0) -> int:
    gap = max(0.0, TARGET - topic.mastery) / TARGET
    raw = topic.est_minutes * pace * gap
    return 0 if gap < 0.04 else max(MIN_BLOCK, int(math.ceil(raw / 5) * 5))


def after_session(topic: Topic, minutes: int, confidence: int, kind: str, today: date,
                  pace: float = 1.0) -> tuple[float, float]:
    """New (mastery, stability) after a finished session. Confidence is 1 to 5."""
    factor = {1: 0.5, 2: 0.7, 3: 0.9, 4: 1.0, 5: 1.1}[confidence]
    if kind == "review":
        mastery = min(1.0, topic.mastery + 0.03 * confidence)
        stability = topic.stability * (1.7 if confidence >= 3 else 0.8)
    else:
        gain = TARGET * minutes / max(topic.est_minutes * pace, 1) * factor
        mastery = min(0.9, topic.mastery + gain)
        stability = topic.stability
    return round(mastery, 4), round(min(max(stability, 2.0), 60.0), 2)


def after_quiz(topic: Topic, score: float) -> tuple[float, float]:
    """A quiz is stronger evidence than a feeling, so it moves mastery further."""
    mastery = 0.4 * topic.mastery + 0.6 * score
    stability = topic.stability * (1.6 if score >= 0.7 else 0.7)
    return round(mastery, 4), round(min(max(stability, 2.0), 60.0), 2)


# ------------------------------------------------------------------ free time

def _subtract(spans: list[tuple[int, int]], start: int, end: int) -> list[tuple[int, int]]:
    out = []
    for a, b in spans:
        if end <= a or start >= b:
            out.append((a, b))
            continue
        if a < start:
            out.append((a, start))
        if end < b:
            out.append((end, b))
    return out


def free_spans(day: date, windows: list[Window], effects: Effects,
               not_before: int = 0) -> list[tuple[int, int]]:
    spans = sorted((w.start, w.end) for w in windows if w.weekday == day.weekday())
    if not_before:
        spans = _subtract(spans, 0, not_before)
    for rule in effects.avoid:
        if rule.get("date") and rule["date"] != day.isoformat():
            continue
        if rule.get("weekdays") and day.weekday() not in rule["weekdays"]:
            continue
        spans = _subtract(spans, rule.get("start", 0), rule.get("end", 24 * 60))
    return [(a, b) for a, b in spans if b - a >= MIN_BLOCK]


# ------------------------------------------------------------------ priorities

SLACK = 0.6   # leave weak hours free only while work fills less than this share of the rest


def settle_weak_hours(subjects, topics, windows, effects: Effects, today: date) -> tuple[Effects, dict]:
    """
    A student may rarely study late at night, but dropping those hours is only
    sensible while there is time to spare. Returns the effects to use and the decision.
    """
    if not effects.weak:
        return effects, {}
    without = replace(effects, avoid=effects.avoid + [effects.weak], weak=None)
    pressure = max(subject_load(subjects, topics, windows, without, today), default=0.0)
    if pressure <= SLACK:
        return without, {"kept_free": True, "pressure": round(pressure, 2)}
    return replace(effects, weak=None), {"kept_free": False, "pressure": round(pressure, 2)}


def subject_load(subjects, topics, windows, effects, today) -> list[float]:
    """For each exam date: all work due by then over all free time before then."""
    out = []
    for exam in sorted({s.exam_date for s in subjects if s.exam_date > today}):
        ids = {s.id for s in subjects if today < s.exam_date <= exam}
        need = sum(minutes_needed(t, effects.pace.get(t.subject_id, 1.0))
                   for t in topics if t.subject_id in ids)
        days = min((exam - today).days, HORIZON)
        free = sum(b - a for i in range(days)
                   for a, b in free_spans(today + timedelta(i), windows, effects))
        out.append(need / free if free else (9.0 if need else 0.0))
    return out


def subject_pressure(subjects, topics, windows, effects, today) -> dict[int, float]:
    """Work left before each exam divided by the free time left before it."""
    out = {}
    for s in subjects:
        need = sum(minutes_needed(t, effects.pace.get(s.id, 1.0))
                   for t in topics if t.subject_id == s.id)
        days = min((s.exam_date - today).days, HORIZON)
        free = sum(b - a for i in range(max(days, 0))
                   for a, b in free_spans(today + timedelta(i), windows, effects))
        out[s.id] = need / free if free else (1.0 if need else 0.0)
    return out


def priority(topic: Topic, subject: Subject, day: date, need: int, pressure: float,
             effects: Effects) -> tuple[float, dict]:
    days_left = max((subject.exam_date - day).days, 1)
    parts = {
        "urgency": 3.0 / math.sqrt(days_left) + 2.0 * min(pressure, 1.5),
        "gap": 0.6 + (TARGET - min(current_mastery(topic, day), TARGET)) / TARGET,
        "difficulty": 0.85 + 0.05 * topic.difficulty,
        "weight": subject.weight,
        "memory": effects.boost.get(subject.id, 1.0),
        "order": 1.0 / (1.0 + 0.04 * topic.position),
    }
    score = math.prod(parts.values())
    return score, {k: round(v, 2) for k, v in parts.items()} | {"days_left": days_left, "need": need}


# ------------------------------------------------------------------ schedule

def schedule(subjects: list[Subject], topics: list[Topic], windows: list[Window],
             effects: Effects, today: date, now: int = 0, triage: int = 0,
             horizon: int = HORIZON) -> tuple[list[Block], dict[int, int]]:
    """
    Fill free time greedily, always giving the next slot to the topic that needs
    it most. Returns the blocks and the minutes that did not fit, per topic.

    `triage` is raised by the agent when work does not fit:
    0 = normal, 1 = shorten lower-value topics and use all free time, 2 = shorten harder.
    """
    subj = {s.id: s for s in subjects if s.exam_date > today}
    topics = [t for t in topics if t.subject_id in subj]
    by_id = {t.id: t for t in topics}
    pressure = subject_pressure(list(subj.values()), topics, windows, effects, today)
    load = effects.load if triage == 0 else 1.0
    cut = {0: 1.0, 1: 0.75, 2: 0.55}[min(triage, 2)]

    remaining: dict[int, int] = {}
    for t in topics:
        need = minutes_needed(t, effects.pace.get(t.subject_id, 1.0))
        if need and cut < 1 and t.difficulty * subj[t.subject_id].weight <= 3.6:
            need = max(MIN_BLOCK, int(need * cut // 5 * 5))
        remaining[t.id] = need

    # Topics already learned come back when the forgetting curve says so.
    due: dict[int, list[date]] = {}
    for t in topics:
        if t.mastery >= TARGET * 0.6 and t.last_studied and remaining[t.id] <= t.est_minutes * 0.3:
            first = t.last_studied + timedelta(days=max(2, round(t.stability)))
            due[t.id] = [max(first, today)]

    finished: dict[int, tuple[date, int]] = {}  # when each topic's learning ends in this plan
    blocks: list[Block] = []
    last_exam = max((s.exam_date for s in subj.values()), default=today)
    days = min((last_exam - today).days, horizon)

    for offset in range(days):
        day = today + timedelta(offset)
        spans = free_spans(day, windows, effects, now if offset == 0 else 0)
        budget = int(sum(b - a for a, b in spans) * load)
        # Give the student's best hours away first so hard topics land in them.
        if effects.best:
            lo, hi = DAYPARTS[effects.best]
            spans.sort(key=lambda s: (not (s[0] < hi and s[1] > lo), s[0]))
        used_today: dict[int, int] = {}
        reviewed: set[int] = set()
        day_blocks: list[Block] = []

        for a, b in spans:
            cursor, previous, run = a, None, 0
            while b - cursor >= MIN_BLOCK and budget >= MIN_BLOCK:
                in_best = bool(effects.best) and daypart(cursor) == effects.best
                choice, best_score = None, 0.0
                for t in topics:
                    s = subj[t.subject_id]
                    if day >= s.exam_date:
                        continue
                    is_due = (t.id in due and due[t.id] and due[t.id][0] <= day
                              and t.id not in reviewed)
                    need = remaining[t.id]
                    if need <= 0 and not is_due:
                        continue
                    if need > 0 and t.prereq_id in by_id:
                        p = by_id[t.prereq_id]
                        if p.mastery < 0.5 and (remaining[p.id] > 0 or finished.get(p.id, (day, 0)) > (day, cursor)):
                            continue  # the best hours are filled first, so "earlier" has to be checked
                    score, why = priority(t, s, day, need, pressure[s.id], effects)
                    kind = "learn"
                    if is_due and need < MIN_BLOCK * 2:
                        kind = "review"
                        score *= 1.25 if (s.exam_date - day).days > 2 else 1.8
                    # Variety: do not sit with one subject for too long.
                    score *= 0.55 if previous == s.id and run >= 2 else 1.0
                    score /= 1 + used_today.get(s.id, 0) / 150
                    if in_best:
                        score *= 0.8 + 0.12 * t.difficulty
                    if score > best_score:
                        choice, best_score = (t, kind, why), score
                if not choice:
                    break
                t, kind, why = choice
                if kind == "review":
                    minutes = min(REVIEW_MINUTES, b - cursor)
                else:
                    minutes = min(effects.max_block, remaining[t.id], b - cursor, max(budget, MIN_BLOCK))
                    left = remaining[t.id] - minutes
                    if 0 < left < 15 and minutes + left <= b - cursor:
                        minutes += left
                    minutes = max(MIN_BLOCK, minutes // 5 * 5)
                day_blocks.append(Block(t.id, t.subject_id, day, cursor, minutes, kind,
                                        why | {"score": round(best_score, 2)}))
                budget -= minutes
                used_today[t.subject_id] = used_today.get(t.subject_id, 0) + minutes
                if kind == "review":
                    reviewed.add(t.id)
                    due[t.id].pop(0)
                    if not due[t.id]:
                        due[t.id] = [day + timedelta(days=max(4, round(t.stability * 1.7)))]
                else:
                    remaining[t.id] -= minutes
                    if remaining[t.id] <= 0:
                        finished[t.id] = (day, cursor + minutes)
                        due[t.id] = [day + timedelta(g) for g in REVIEW_GAPS]
                run = run + 1 if previous == t.subject_id else 1
                previous = t.subject_id
                cursor += minutes + BREAK
        blocks += sorted(day_blocks, key=lambda x: x.start)

    return blocks, {k: v for k, v in remaining.items() if v > 0}


def validate(blocks: list[Block], subjects: list[Subject], topics: list[Topic],
             windows: list[Window], effects: Effects, today: date, now: int = 0,
             unplaced: dict[int, int] | None = None) -> list[dict]:
    """Independent check of a finished plan. Returns a list of issues."""
    issues = []
    subj = {s.id: s for s in subjects}
    names = {t.id: t.name for t in topics}
    prereq = {t.id: t.prereq_id for t in topics}
    mastery = {t.id: t.mastery for t in topics}
    by_day: dict[date, list[Block]] = {}
    for b in blocks:
        by_day.setdefault(b.day, []).append(b)
        if b.day >= subj[b.subject_id].exam_date:
            issues.append({"level": "error", "code": "after_exam",
                           "text": f"{names[b.topic_id]} is planned on or after its exam"})
    for day, items in by_day.items():
        items.sort(key=lambda b: b.start)
        spans = free_spans(day, windows, effects, now if day == today else 0)
        for b in items:
            if not any(a <= b.start and b.end <= z for a, z in spans):
                issues.append({"level": "error", "code": "outside_hours",
                               "text": f"{names[b.topic_id]} falls outside free time on {day:%d %b}"})
        for x, y in zip(items, items[1:]):
            if y.start < x.end:
                issues.append({"level": "error", "code": "overlap",
                               "text": f"Two sessions overlap on {day:%d %b}"})
    first_learn: dict[int, tuple] = {}
    for b in sorted(blocks, key=lambda b: (b.day, b.start)):
        first_learn.setdefault(b.topic_id, (b.day, b.start))
    for tid, when in first_learn.items():
        p = prereq.get(tid)
        if p in first_learn and mastery.get(p, 1) < 0.5 and mastery.get(tid, 0) < 0.5 \
                and first_learn[p] > when:
            issues.append({"level": "error", "code": "prerequisite",
                           "text": f"{names[tid]} starts before {names[p]}"})
    if unplaced:
        minutes = sum(unplaced.values())
        issues.append({"level": "tight", "code": "does_not_fit", "minutes": minutes,
                       "topics": [names[t] for t in unplaced],
                       "text": f"{minutes} minutes across {len(unplaced)} topics do not fit before the exams"})
    return issues


# ------------------------------------------------------------------ comparing plans

def diff(old: list[Block], new: list[Block]) -> list[dict]:
    """Match sessions topic by topic, in order, and say what changed."""
    changes = []
    keys = {(b.topic_id, b.kind) for b in old + new}
    for key in keys:
        a = sorted((b for b in old if (b.topic_id, b.kind) == key), key=lambda b: (b.day, b.start))
        z = sorted((b for b in new if (b.topic_id, b.kind) == key), key=lambda b: (b.day, b.start))
        same = {(b.day, b.start) for b in a} & {(b.day, b.start) for b in z}
        a = [b for b in a if (b.day, b.start) not in same]
        z = [b for b in z if (b.day, b.start) not in same]
        for x, y in zip(a, z):
            changes.append({"change": "moved", "from": x, "to": y})
        changes += [{"change": "removed", "from": x, "to": None} for x in a[len(z):]]
        changes += [{"change": "added", "from": None, "to": y} for y in z[len(a):]]
    return sorted(changes, key=lambda c: ((c["to"] or c["from"]).day, (c["to"] or c["from"]).start))
