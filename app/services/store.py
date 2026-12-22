"""Reading and changing study data. Routes and the agent both go through here."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func, select

from app.db import Session
from app.models import Availability, Block, Card, Memory, Plan, Student, Subject, Topic
from app.planner import core
from app.planner.reflect import Session as Past
from app.planner.reflect import reflect

GRACE = 15  # minutes after a session ends before it counts as missed


def now_minutes() -> int:
    n = datetime.now()
    return n.hour * 60 + n.minute


def clock(minute: int) -> str:
    h, m = divmod(int(minute), 60)
    return f"{(h % 12) or 12}:{m:02d} {'am' if h % 24 < 12 else 'pm'}"


def day_name(day: date) -> str:
    gap = (day - date.today()).days
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(gap, f"{day:%a} {day.day} {day:%b}")


def length(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h}h {m}m" if h and m else f"{h}h" if h else f"{m}m"


def student() -> Student | None:
    return Session.scalar(select(Student).limit(1))


def subjects() -> list[Subject]:
    return list(Session.scalars(select(Subject).order_by(Subject.exam_date, Subject.id)))


def topics() -> list[Topic]:
    return list(Session.scalars(select(Topic).order_by(Topic.subject_id, Topic.position)))


def windows() -> list[Availability]:
    return list(Session.scalars(select(Availability).order_by(Availability.weekday, Availability.start)))


def blocks(start: date | None = None, end: date | None = None,
           statuses: tuple[str, ...] = ("planned", "done", "missed")) -> list[Block]:
    q = select(Block).where(Block.status.in_(statuses))
    if start:
        q = q.where(Block.day >= start)
    if end:
        q = q.where(Block.day <= end)
    return list(Session.scalars(q.order_by(Block.day, Block.start)))


def active_plan() -> Plan | None:
    return Session.scalar(select(Plan).where(Plan.status == "active").order_by(Plan.id.desc()).limit(1))


def proposed_plan() -> Plan | None:
    return Session.scalar(select(Plan).where(Plan.status == "proposed").order_by(Plan.id.desc()).limit(1))


def memories(status: str = "active") -> list[Memory]:
    return list(Session.scalars(select(Memory).where(Memory.status == status)
                                .order_by(Memory.pinned.desc(), Memory.source.desc(), Memory.id.desc())))


# ------------------------------------------------------------------ core objects

def to_core_topic(t: Topic) -> core.Topic:
    return core.Topic(t.id, t.subject_id, t.name, t.est_minutes, t.difficulty, t.mastery,
                      t.last_studied, t.stability, t.prereq_id, t.position)


def to_core_block(b: Block) -> core.Block:
    return core.Block(b.topic_id, b.topic.subject_id, b.day, b.start, b.minutes, b.kind, b.why or {})


def core_state() -> dict:
    return {
        "subjects": [core.Subject(s.id, s.name, s.exam_date, s.weight) for s in subjects()],
        "topics": [to_core_topic(t) for t in topics()],
        "windows": [core.Window(w.weekday, w.start, w.end) for w in windows()],
    }


def memory_dicts() -> list[dict]:
    today = date.today().isoformat()
    return [{"id": m.id, "text": m.text, "effect": m.effect, "source": m.source, "kind": m.kind,
             "pinned": m.pinned, "weight": m.weight}
            for m in memories()
            if not (m.effect and m.effect.get("date") and m.effect["date"] < today)]


# ------------------------------------------------------------------ changes

def sweep_missed() -> int:
    """Planned sessions whose time has passed become missed."""
    today, now = date.today(), now_minutes()
    count = 0
    for b in blocks(end=today, statuses=("planned",)):
        if b.day < today or b.end + GRACE < now:
            b.status = "missed"
            count += 1
    if count:
        Session.commit()
    return count


def finish_block(b: Block, minutes: int, confidence: int, note: str = "") -> dict:
    t = b.topic
    before = t.mastery
    pace = pace_for(t.subject_id)
    t.mastery, t.stability = core.after_session(to_core_topic(t), minutes, confidence, b.kind,
                                                date.today(), pace)
    t.last_studied = date.today()
    now = now_minutes()
    if b.day != date.today() or b.start > now:
        # Finished at another time than planned. Keep the real time, or the agent
        # would learn the wrong habits from it.
        b.day, b.start = date.today(), max(0, now - minutes)
    b.status, b.actual_minutes, b.confidence, b.note = "done", minutes, confidence, note[:2000]
    return {"topic": t.name, "before": before, "after": t.mastery}


def pace_for(subject_id: int) -> float:
    for m in memories():
        if m.effect and m.effect.get("type") == "pace" and m.effect.get("subject_id") == subject_id:
            return m.effect["factor"]
    return 1.0


def move_block(b: Block, day: date, start: int) -> str | None:
    """Move a session by hand. Returns a reason when it is not allowed."""
    if b.status not in ("planned", "missed"):
        return "Only upcoming sessions can move."
    if day < date.today() or (day == date.today() and start < now_minutes() - 5):
        return "That time has already passed."
    if day >= b.topic.subject.exam_date:
        return f"That is on or after the {b.topic.subject.name} exam."
    if start < 0 or start + b.minutes > 24 * 60:
        return "That runs past midnight."
    for other in blocks(day, day, ("planned",)):
        if other.id != b.id and start < other.end and other.start < start + b.minutes:
            return f"That overlaps {other.topic.name} at {clock(other.start)}."
    b.day, b.start, b.pinned, b.status = day, start, True, "planned"
    return None


def remember(text: str, effect: dict | None = None, kind: str = "note", source: str = "you",
             key: str | None = None, evidence: str = "") -> Memory:
    if key:
        existing = Session.scalar(select(Memory).where(Memory.key == key))
        if existing:
            if existing.status == "muted" and source == "noticed":
                return existing
            existing.text, existing.effect, existing.evidence = text[:400], effect, evidence
            existing.status, existing.kind, existing.source = "active", kind, source
            return existing
    m = Memory(text=text[:400], effect=effect, kind=kind, source=source, key=key, evidence=evidence[:200])
    Session.add(m)
    Session.flush()
    return m


def learn_patterns() -> list[Memory]:
    """Refresh what the agent has noticed. Patterns that no longer hold are dropped."""
    since = date.today() - timedelta(days=42)
    past = [Past(b.topic.subject_id, b.start, b.minutes, b.actual_minutes, b.status == "done", b.kind)
            for b in blocks(since, date.today(), ("done", "missed"))]
    found = reflect(past, {s.id: s.name for s in subjects()})
    keys = {f["key"] for f in found}
    for m in memories():
        if m.source == "noticed" and m.key and m.key not in keys and not m.pinned:
            Session.delete(m)
    return [m for m in (remember(f["text"], f["effect"], f["kind"], "noticed", f["key"], f["evidence"])
                        for f in found) if m.status == "active"]


def apply_plan(plan: Plan) -> None:
    """Make a proposed plan the active one."""
    today, now = date.today(), now_minutes()
    old = active_plan()
    if old and old.id != plan.id:
        old.status = "archived"
    for b in blocks(today, statuses=("planned",)):
        if not b.pinned and not (b.day == today and b.start <= now):
            b.status = "replaced"
    for b in plan.blocks:
        if b.status == "proposed":
            late = b.day < today or (b.day == today and b.start < now)
            b.status = "replaced" if late else "planned"
    plan.status = "active"


def decline_plan(plan: Plan) -> None:
    plan.status = "declined"
    for b in plan.blocks:
        if b.status == "proposed":
            b.status = "replaced"


# ------------------------------------------------------------------ figures

def due_cards() -> int:
    return Session.scalar(select(func.count(Card.id)).where(Card.due <= date.today())) or 0


def needs_review(t: Topic, today: date | None = None) -> bool:
    """A learned topic that has probably slipped. These get a folded corner."""
    today = today or date.today()
    if t.mastery < core.TARGET * 0.6 or not t.last_studied:
        return False
    return (today - t.last_studied).days >= max(2, round(t.stability))


def streak() -> int:
    days = {b.day for b in blocks(statuses=("done",))}
    today = date.today()
    cursor = today if today in days else today - timedelta(1)
    count = 0
    while cursor in days:
        count, cursor = count + 1, cursor - timedelta(1)
    return count


def readiness(s: Subject, on: date | None = None) -> float:
    if not s.topics:
        return 0.0
    on = on or date.today()
    return sum(core.current_mastery(to_core_topic(t), on) for t in s.topics) / len(s.topics)


def forecast(s: Subject) -> float:
    """Expected readiness on exam day if the current plan is followed."""
    if not s.topics:
        return 0.0
    state = {t.id: to_core_topic(t) for t in s.topics}
    pace = pace_for(s.id)
    for b in blocks(date.today(), s.exam_date, ("planned",)):
        t = state.get(b.topic_id)
        if t:
            t.mastery, t.stability = core.after_session(t, b.minutes, 4, b.kind, b.day, pace)
            t.last_studied = b.day
    return sum(core.current_mastery(t, s.exam_date) for t in state.values()) / len(state)
