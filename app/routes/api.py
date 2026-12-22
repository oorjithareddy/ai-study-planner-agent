"""JSON endpoints. Agent endpoints stream one JSON object per line."""

from __future__ import annotations

import json
import logging
from datetime import date

from flask import Blueprint, Response, jsonify, request, stream_with_context
from werkzeug.exceptions import HTTPException

from app.agent import coach_graph, planner_graph
from app.db import Session, transaction
from app.models import Availability, Block, Card, Memory, Message, Plan, Quiz, Student, Subject, Topic
from app.planner.core import DAYPARTS
from app.services import demo, store, study

api = Blueprint("api", __name__)
log = logging.getLogger(__name__)
COLORS = ("yellow", "pink", "sky", "mint", "orange", "violet")


class Problem(Exception):
    """A mistake the student can fix. The text is shown as is."""

    def __init__(self, text: str, status: int = 400):
        self.text, self.status = text, status


@api.errorhandler(Problem)
def problem(e: Problem):
    Session.rollback()
    return jsonify(error=e.text), e.status


@api.errorhandler(Exception)
def crash(e: Exception):
    if isinstance(e, HTTPException):
        text = "That file is too large." if e.code == 413 else e.description
        return jsonify(error=text), e.code
    Session.rollback()
    log.exception("Request failed")
    return jsonify(error="Something broke on the server. The terminal has the details."), 500


def body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def get(model, key):
    return Session.get(model, key) or _missing(model.__name__)


def _missing(name: str):
    raise Problem(f"That {name.lower()} no longer exists.", 404)


def number(data: dict, key: str, low: float, high: float, default=None, kind=int):
    value = data.get(key, default)
    try:
        value = kind(value)
    except (TypeError, ValueError):
        raise Problem(f"{key.replace('_', ' ').capitalize()} must be a number.") from None
    if not low <= value <= high:
        raise Problem(f"{key.replace('_', ' ').capitalize()} must be between {low} and {high}.")
    return value


def words(data: dict, key: str, limit: int, label: str | None = None) -> str:
    value = str(data.get(key) or "").strip()
    if not value:
        raise Problem(f"{label or key.capitalize()} is empty.")
    return value[:limit]


def day(value, label: str = "Date") -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise Problem(f"{label} is not a valid date.") from None


def ndjson(events):
    def lines():
        try:
            for event in events:
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except Exception:
            Session.rollback()
            log.exception("Agent run failed")
            yield json.dumps({"event": "error", "error": "The agent stopped early. Nothing was changed."}) + "\n"
    return Response(stream_with_context(lines()), mimetype="application/x-ndjson",
                    headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ setup and settings

def _hours(rows) -> list[Availability]:
    if not isinstance(rows, list) or len(rows) != 7:
        raise Problem("Study hours need all seven days.")
    out = []
    for wd, spans in enumerate(rows):
        previous = -1
        for span in sorted(spans):
            a, b = int(span[0]), int(span[1])
            if not 0 <= a < b <= 1440:
                raise Problem("A study window must end after it starts.")
            if a < previous:
                raise Problem("Two study windows overlap on the same day.")
            previous = b
            out.append(Availability(weekday=wd, start=a, end=b))
    if not out:
        raise Problem("Add at least one study window.")
    return out


def _add_topics(s: Subject, rows: list) -> None:
    made = {t.name.lower(): t for t in s.topics}
    position = max((t.position for t in s.topics), default=-1) + 1
    for row in rows[:study.MAX_TOPICS]:
        name = str(row.get("name") or "").strip()[:160]
        if not name or name.lower() in made:
            continue
        t = Topic(name=name, unit=str(row.get("unit") or "")[:120],
                  est_minutes=number(row, "est_minutes", 20, 600, 90), difficulty=number(row, "difficulty", 1, 5, 3),
                  mastery=number(row, "mastery", 0, 1, 0, float), position=position)
        if t.mastery:
            t.last_studied = date.today()
        s.topics.append(t)
        Session.flush()
        needs = made.get(str(row.get("builds_on") or "").lower())
        t.prereq_id = needs.id if needs else None
        made[name.lower()] = t
        position += 1


def _make_subject(data: dict) -> Subject:
    exam = day(data.get("exam_date"), "Exam date")
    if exam <= date.today():
        raise Problem("The exam date has to be in the future.")
    color = data.get("color") if data.get("color") in COLORS else COLORS[len(store.subjects()) % len(COLORS)]
    s = Subject(name=words(data, "name", 120, "Subject name"), code=str(data.get("code") or "")[:20],
                color=color, exam_date=exam, weight=number(data, "weight", 0.5, 2, 1, float))
    Session.add(s)
    Session.flush()
    _add_topics(s, data.get("topics") or [])
    return s


@api.post("/setup")
def setup():
    data = body()
    rows = data.get("subjects") or []
    if not rows:
        raise Problem("Add at least one subject.")
    demo.clear()
    with transaction():
        Session.add(Student(name=str(data.get("name") or "").strip()[:80],
                            max_block=number(data, "max_block", 20, 120, 50)))
        Session.add_all(_hours(data.get("hours")))
        for row in rows:
            _make_subject(row)
        if not store.topics():
            raise Problem("Add at least one topic.")
    return jsonify(ok=True)


@api.post("/demo")
def load_demo():
    demo.load()
    return jsonify(ok=True)


@api.post("/clear")
def clear():
    demo.clear()
    return jsonify(ok=True)


@api.post("/settings")
def settings():
    data, me = body(), store.student()
    with transaction():
        if "name" in data:
            me.name = str(data["name"]).strip()[:80]
        if "max_block" in data:
            me.max_block = number(data, "max_block", 20, 120)
        if "load" in data:
            me.load = number(data, "load", 0.4, 1, kind=float)
        if data.get("replan_mode") in ("ask", "auto"):
            me.replan_mode = data["replan_mode"]
        if "hours" in data:
            rows = _hours(data["hours"])
            Session.query(Availability).delete()
            Session.add_all(rows)
    return jsonify(ok=True)


@api.post("/syllabus")
def syllabus():
    upload = request.files.get("file")
    if upload:
        try:
            text = study.read_file(upload.filename or "", upload.read())
        except Exception:
            raise Problem("That file could not be read. Try a text-based PDF, or paste the syllabus.") from None
        subject = request.form.get("subject", "")
    else:
        text, subject = str(body().get("text") or ""), str(body().get("subject") or "")
    if len(text.strip()) < 3:
        raise Problem("No text was found. If this is a scanned PDF, paste the syllabus instead.")
    result = study.draft_syllabus(subject[:120], text)
    if not result["topics"]:
        raise Problem("No topics were found in that text. Put one topic on each line.")
    return jsonify(result)


# ------------------------------------------------------------------ subjects and topics

@api.post("/subjects")
def add_subject():
    with transaction():
        s = _make_subject(body())
    return jsonify(id=s.id)


@api.patch("/subjects/<int:sid>")
def edit_subject(sid):
    data = body()
    with transaction():
        s = get(Subject, sid)
        if "name" in data:
            s.name = words(data, "name", 120, "Subject name")
        if "exam_date" in data:
            s.exam_date = day(data["exam_date"], "Exam date")
        if "weight" in data:
            s.weight = number(data, "weight", 0.5, 2, kind=float)
        if data.get("color") in COLORS:
            s.color = data["color"]
    return jsonify(ok=True)


@api.delete("/subjects/<int:sid>")
def delete_subject(sid):
    with transaction():
        Session.delete(get(Subject, sid))
    return jsonify(ok=True)


@api.post("/subjects/<int:sid>/topics")
def add_topics(sid):
    with transaction():
        _add_topics(get(Subject, sid), body().get("topics") or [])
    return jsonify(ok=True)


@api.patch("/topics/<int:tid>")
def edit_topic(tid):
    data = body()
    with transaction():
        t = get(Topic, tid)
        if "name" in data:
            t.name = words(data, "name", 160, "Topic name")
        if "est_minutes" in data:
            t.est_minutes = number(data, "est_minutes", 20, 600)
        if "difficulty" in data:
            t.difficulty = number(data, "difficulty", 1, 5)
        if "mastery" in data:
            t.mastery, t.last_studied = number(data, "mastery", 0, 1, kind=float), date.today()
        if "prereq_id" in data:
            t.prereq_id = _valid_prereq(t, data["prereq_id"])
    return jsonify(ok=True)


def _valid_prereq(t: Topic, value) -> int | None:
    if not value:
        return None
    p = get(Topic, int(value))
    if p.subject_id != t.subject_id:
        raise Problem("A topic can only build on one from the same subject.")
    seen = p
    while seen:
        if seen.id == t.id:
            raise Problem("That would make two topics wait for each other.")
        seen = Session.get(Topic, seen.prereq_id) if seen.prereq_id else None
    return p.id


@api.delete("/topics/<int:tid>")
def delete_topic(tid):
    with transaction():
        Session.delete(get(Topic, tid))
    return jsonify(ok=True)


# ------------------------------------------------------------------ sessions

@api.post("/blocks/<int:bid>/finish")
def finish(bid):
    data = body()
    with transaction():
        b = get(Block, bid)
        if b.status not in ("planned", "missed"):
            raise Problem("That session is already finished.")
        result = store.finish_block(b, number(data, "minutes", 1, 600, b.minutes),
                                    number(data, "confidence", 1, 5, 3), str(data.get("note") or ""))
    return jsonify(result | {"topic_id": b.topic_id, "low": b.confidence <= 2})


@api.post("/blocks/<int:bid>/miss")
def miss(bid):
    with transaction():
        b = get(Block, bid)
        if b.status != "planned":
            raise Problem("Only upcoming sessions can be skipped.")
        b.status = "missed"
    return jsonify(ok=True)


@api.post("/blocks/<int:bid>/move")
def move(bid):
    data = body()
    with transaction():
        b = get(Block, bid)
        reason = store.move_block(b, day(data.get("day")), number(data, "start", 0, 1439))
        if reason:
            raise Problem(reason, 409)
    return jsonify(ok=True, when=f"{store.day_name(b.day)} at {store.clock(b.start)}")


# ------------------------------------------------------------------ the agent

@api.post("/agent/replan")
def replan():
    data = body()
    if not store.topics():
        raise Problem("Add a subject with topics first.")
    return ndjson(planner_graph.stream(str(data.get("reason") or "You asked for a new plan")[:200],
                                       bool(data.get("force", True))))


@api.get("/plans/<int:pid>")
def show_plan(pid):
    p = get(Plan, pid)
    names = {t.id: t for t in store.topics()}

    def when(v):
        return {"day": store.day_name(date.fromisoformat(v[0])), "time": store.clock(v[1]), "minutes": v[2]} if v else None

    changes = [{"change": c["change"], "topic": names[c["topic_id"]].name, "kind": c["kind"],
                "color": names[c["topic_id"]].subject.color, "from": when(c["from"]), "to": when(c["to"])}
               for c in p.changes if c["topic_id"] in names]
    used = [m.text for m in store.memories() if m.id in (p.memory_ids or [])]
    return jsonify(id=p.id, status=p.status, note=p.note, trigger=p.trigger, issues=p.issues, changes=changes,
                   memories=used, sessions=len(p.blocks))


@api.post("/plans/<int:pid>/<any(accept,decline):action>")
def settle(pid, action):
    with transaction():
        p = get(Plan, pid)
        if p.status != "proposed":
            raise Problem("That plan has already been settled.", 409)
        (store.apply_plan if action == "accept" else store.decline_plan)(p)
    return jsonify(ok=True)


@api.post("/coach")
def coach():
    return ndjson(coach_graph.stream(words(body(), "text", 2000, "Your message")))


@api.delete("/coach")
def clear_coach():
    with transaction():
        Session.query(Message).delete()
    return jsonify(ok=True)


# ------------------------------------------------------------------ memory

@api.post("/memory")
def add_memory():
    data = body()
    kind = data.get("type")
    effect, key, group = None, None, "rule"
    if kind == "max_block":
        effect, key = {"type": kind, "minutes": number(data, "minutes", 20, 120)}, "you:max_block"
    elif kind == "best":
        if data.get("daypart") not in DAYPARTS:
            raise Problem("Choose a time of day.")
        effect, key = {"type": kind, "daypart": data["daypart"]}, "you:best"
    elif kind == "boost":
        s = get(Subject, number(data, "subject_id", 1, 1e9))
        effect, key, group = {"type": kind, "subject_id": s.id, "factor": 1.4}, f"you:boost:{s.id}", "focus"
    elif kind == "avoid":
        a, b = number(data, "start", 0, 1439), number(data, "end", 1, 1440)
        if b <= a:
            raise Problem("The end time has to be after the start time.")
        effect = {"type": kind, "start": a, "end": b}
        if data.get("weekdays"):
            effect["weekdays"] = sorted({int(d) for d in data["weekdays"] if 0 <= int(d) <= 6})
    else:
        group = "note"
    with transaction():
        m = store.remember(words(data, "text", 400, "The memory"), effect, group, "you", key)
    return jsonify(id=m.id)


@api.patch("/memory/<int:mid>")
def edit_memory(mid):
    data = body()
    with transaction():
        m = get(Memory, mid)
        if "pinned" in data:
            m.pinned = bool(data["pinned"])
        if "text" in data:
            m.text = words(data, "text", 400, "The memory")
        if data.get("status") == "active":
            m.status = "active"
    return jsonify(ok=True)


@api.delete("/memory/<int:mid>")
def forget(mid):
    with transaction():
        m = get(Memory, mid)
        if m.source == "noticed" and m.status == "active":
            m.status, m.pinned = "muted", False
        else:
            Session.delete(m)
    return jsonify(ok=True)


# ------------------------------------------------------------------ practice

@api.post("/quiz")
def new_quiz():
    with transaction():
        t = get(Topic, number(body(), "topic_id", 1, 1e9))
        q = study.make_quiz(t)
        if not q:
            raise Problem("There are no saved questions for this topic. Add a Gemini key to write new ones.")
    return jsonify(id=q.id)


@api.post("/quiz/<int:qid>")
def submit_quiz(qid):
    answers = body().get("answers")
    with transaction():
        q = get(Quiz, qid)
        if q.score is not None:
            raise Problem("This quiz is already marked.", 409)
        if not isinstance(answers, list) or len(answers) != len(q.items):
            raise Problem("Answer every question first.")
        result = study.grade(q, answers)
    return jsonify(result | {"items": q.items, "topic": q.topic.name})


@api.post("/cards/make")
def make_cards():
    with transaction():
        made = study.make_cards(get(Topic, number(body(), "topic_id", 1, 1e9)))
    if not made:
        raise Problem("No new cards for this topic. Add a Gemini key to write more, or add your own.")
    return jsonify(count=len(made))


@api.post("/cards")
def add_card():
    data = body()
    with transaction():
        t = get(Topic, number(data, "topic_id", 1, 1e9))
        Session.add(Card(topic=t, front=words(data, "front", 1000, "The front"), back=words(data, "back", 2000, "The back")))
    return jsonify(ok=True)


@api.post("/cards/<int:cid>/rate")
def rate_card(cid):
    with transaction():
        c = get(Card, cid)
        study.grade_card(c, number(body(), "rating", 0, 3))
    return jsonify(due=store.day_name(c.due))


@api.delete("/cards/<int:cid>")
def delete_card(cid):
    with transaction():
        Session.delete(get(Card, cid))
    return jsonify(ok=True)


# ------------------------------------------------------------------ lab

@api.post("/lab")
def lab():
    from simulation.simulate import simulate
    data = body()
    return jsonify(simulate(number(data, "students", 5, 60, 30), number(data, "seed", 1, 9999, 3)))
