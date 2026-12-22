"""Server-rendered pages."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, Response, abort, redirect, render_template, request, url_for
from sqlalchemy import func, select

from app import config
from app.agent import llm
from app.agent.coach_graph import why_sentences
from app.db import Session
from app.models import AgentRun, Block, Card, Message, Plan, Quiz, Subject, Topic
from app.planner import core
from app.services import store, study

pages = Blueprint("pages", __name__)

NAV = [
    ("Study", [("today", "Today"), ("plan", "Plan"), ("subjects", "Subjects"), ("practice", "Practice")]),
    ("Agent", [("coach", "Coach"), ("memory", "Memory"), ("agent", "How it decides")]),
    ("Results", [("progress", "Progress"), ("lab", "Lab")]),
]


@pages.app_context_processor
def shared():
    me = store.student()
    waiting = store.proposed_plan() if me else None
    soon = (date.today() + timedelta(7)).isoformat()
    return {
        "week_changes": sum((c["to"] or c["from"])[0] < soon for c in waiting.changes) if waiting else 0,
        "nav": NAV, "me": me, "today": date.today(), "clock": store.clock, "day_name": store.day_name,
        "length": store.length, "ai_on": llm.available(), "model": config.GEMINI_MODEL,
        "waiting": waiting, "why": why_sentences, "needs_review": store.needs_review,
        "level": level,
    }


def level(mastery: float) -> str:
    if mastery >= core.TARGET:
        return "Learned"
    if mastery >= 0.5:
        return "Getting there"
    return "Started" if mastery > 0.05 else "Not started"


@pages.before_request
def need_setup():
    if request.endpoint in ("pages.setup", "pages.health"):
        return None
    if not store.student():
        return redirect(url_for("pages.setup"))
    store.sweep_missed()
    return None


@pages.get("/health")
def health():
    Session.execute(select(1))
    return {"status": "ok", "database": Session.get_bind().dialect.name, "gemini": llm.available()}


@pages.get("/setup")
def setup():
    return render_template("setup.html", page="setup")


@pages.get("/")
def today():
    day = date.today()
    blocks = store.blocks(day, day)
    now = store.now_minutes()
    upcoming = [b for b in blocks if b.status == "planned"]
    current = next((b for b in upcoming if b.end > now), None)
    starts = [b.start for b in blocks] + [w.start for w in store.windows() if w.weekday == day.weekday()]
    ends = [b.end for b in blocks] + [w.end for w in store.windows() if w.weekday == day.weekday()]
    first, last = (min(starts) // 60, -(-max(ends) // 60)) if starts else (8, 20)
    review = [t for t in store.topics() if store.needs_review(t)]
    review.sort(key=lambda t: core.retention(store.to_core_topic(t), day))
    active = store.active_plan()
    missed = [b for b in store.blocks(day - timedelta(3), day, ("missed",))]
    exams = [{"s": s, "days": (s.exam_date - day).days, "now": store.readiness(s), "then": store.forecast(s)}
             for s in store.subjects() if s.exam_date >= day]
    return render_template("today.html", page="today", blocks=blocks, current=current, now=now, first=first,
                           last=last, review=review[:4], due=store.due_cards(), active=active, exams=exams,
                           missed=missed, streak=store.streak(), gaps=_gaps(blocks, first, last),
                           hello=("Good morning" if now < 720 else "Good afternoon" if now < 1020 else "Good evening"))


def _gaps(blocks, first, last):
    """Collapse hours with nothing in them so the day page stays readable."""
    busy = {h for b in blocks for h in range(b.start // 60, (b.end - 1) // 60 + 1)}
    rows, h = [], first
    while h < last:
        if h in busy:
            rows.append({"hour": h, "blocks": [b for b in blocks if b.start // 60 == h]})
            h += 1
        else:
            end = h
            while end < last and end not in busy:
                end += 1
            rows.append({"hour": h, "gap": end - h, "until": end})
            h = end
    return rows


@pages.get("/plan")
def plan():
    try:
        anchor = date.fromisoformat(request.args.get("week", ""))
    except ValueError:
        anchor = date.today()
    monday = anchor - timedelta(anchor.weekday())
    days = [monday + timedelta(i) for i in range(7)]
    blocks = store.blocks(days[0], days[-1])
    windows = store.windows()
    starts = [b.start for b in blocks] + [w.start for w in windows]
    ends = [b.end for b in blocks] + [w.end for w in windows]
    first, last = (min(starts) // 60, -(-max(ends) // 60)) if starts else (6, 23)
    history = list(Session.scalars(select(Plan).where(Plan.status != "proposed").order_by(Plan.id.desc()).limit(8)))
    grid = [{"day": d, "blocks": [b for b in blocks if b.day == d],
             "free": [w for w in windows if w.weekday == d.weekday()],
             "exams": [s for s in store.subjects() if s.exam_date == d]} for d in days]
    minutes = sum(b.minutes for b in blocks)
    return render_template("plan.html", page="plan", grid=grid, first=first, last=last, monday=monday,
                           before=monday - timedelta(7), after=monday + timedelta(7), history=history,
                           minutes=minutes, now=store.now_minutes(), subjects=store.subjects())


@pages.get("/subjects")
def subjects():
    rows = [{"s": s, "days": (s.exam_date - date.today()).days, "now": store.readiness(s), "then": store.forecast(s),
             "learned": sum(t.mastery >= core.TARGET for t in s.topics)} for s in store.subjects()]
    return render_template("subjects.html", page="subjects", rows=rows)


@pages.get("/subjects/<int:sid>")
def subject(sid: int):
    s = Session.get(Subject, sid) or abort(404)
    units = defaultdict(list)
    for t in s.topics:
        units[t.unit or "Topics"].append(t)
    following = {}
    for b in store.blocks(date.today(), statuses=("planned",)):
        following.setdefault(b.topic_id, b)
    return render_template("subject.html", page="subjects", s=s, units=units, following=following,
                           days=(s.exam_date - date.today()).days, now=store.readiness(s), then=store.forecast(s),
                           names={t.id: t.name for t in s.topics})


@pages.get("/focus/<int:bid>")
def focus(bid: int):
    b = Session.get(Block, bid) or abort(404)
    if b.status not in ("planned", "missed"):
        return redirect(url_for("pages.today"))
    earlier = [x for x in store.blocks(statuses=("done",)) if x.topic_id == b.topic_id and x.note][-3:]
    return render_template("focus.html", page="focus", b=b, earlier=earlier)


@pages.get("/practice")
def practice():
    counts = dict(Session.execute(select(Card.topic_id, func.count(Card.id)).group_by(Card.topic_id)).all())
    due = dict(Session.execute(select(Card.topic_id, func.count(Card.id)).where(Card.due <= date.today())
                               .group_by(Card.topic_id)).all())
    done = list(Session.scalars(select(Quiz).where(Quiz.score.is_not(None)).order_by(Quiz.created_at.desc()).limit(8)))
    ready = {t.id for t in store.topics() if llm.available() or t.name in study.bank()}
    return render_template("practice.html", page="practice", subjects=store.subjects(), counts=counts, due=due,
                           total_due=store.due_cards(), done=done, ready=ready)


@pages.get("/cards")
def cards():
    topic = Session.get(Topic, request.args.get("topic", 0, type=int))
    rows = study.next_cards(topic.id if topic else None)
    return render_template("cards.html", page="practice", topic=topic,
                           cards=[{"id": c.id, "front": c.front, "back": c.back, "topic": c.topic.name,
                                   "color": c.topic.subject.color} for c in rows])


@pages.get("/quiz/<int:qid>")
def quiz(qid: int):
    q = Session.get(Quiz, qid) or abort(404)
    safe = [{"question": i["question"], "options": i["options"]} for i in q.items]
    return render_template("quiz.html", page="practice", q=q, items=safe)


@pages.get("/coach")
def coach():
    rows = list(Session.scalars(select(Message).order_by(Message.id.desc()).limit(40)))[::-1]
    return render_template("coach.html", page="coach", messages=rows, ask=request.args.get("ask", "")[:300])


@pages.get("/memory")
def memory():
    return render_template("memory.html", page="memory", rows=store.memories(), muted=store.memories("muted"),
                           subjects={s.id: s.name for s in store.subjects()})


@pages.get("/agent")
def agent():
    runs = list(Session.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(12)))
    chosen = next((r for r in runs if r.id == request.args.get("run", type=int)), None) \
        or next((r for r in runs if r.graph == "planner"), None)
    return render_template("agent.html", page="agent", runs=runs, chosen=chosen)


@pages.get("/progress")
def progress():
    day = date.today()
    past = store.blocks(day - timedelta(27), day, ("done", "missed"))
    daily = []
    for i in range(13, -1, -1):
        d = day - timedelta(i)
        rows = [b for b in past if b.day == d]
        daily.append({"label": f"{d.day} {d:%b}", "short": f"{d:%a}"[0], "date": d.isoformat(),
                      "done": sum(b.minutes for b in rows if b.status == "done"),
                      "missed": sum(b.minutes for b in rows if b.status == "missed")})
    heat = []
    for part in core.DAYPARTS:
        cells = []
        for wd in range(7):
            rows = [b for b in past if b.day.weekday() == wd and core.daypart(b.start) == part]
            cells.append({"n": len(rows), "done": sum(b.status == "done" for b in rows)})
        heat.append({"part": part, "cells": cells})
    exams = [{"name": s.name, "color": s.color, "now": round(store.readiness(s) * 100),
              "then": round(store.forecast(s) * 100), "days": (s.exam_date - day).days} for s in store.subjects()]
    # Does the student know what they know? Last confidence against the last quiz.
    calibration = []
    for t in store.topics():
        quizzed = [q for q in t.quizzes if q.score is not None]
        rated = [b.confidence for b in t.blocks if b.status == "done" and b.confidence]
        if quizzed and rated:
            calibration.append({"topic": t.name, "felt": rated[-1] * 20, "scored": round(quizzed[-1].score * 100)})
    done = sum(b.status == "done" for b in past)
    return render_template("progress.html", page="progress", exams=exams, heat=heat, streak=store.streak(),
                           daily=daily, calibration=calibration, done=done, total=len(past),
                           hours=sum(b.actual_minutes for b in past if b.status == "done"),
                           weak=sorted(store.topics(), key=lambda t: core.current_mastery(store.to_core_topic(t), day))[:6])


@pages.get("/lab")
def lab():
    path = config.BASE_DIR / "simulation" / "results.json"
    results = json.loads(path.read_text()) if path.exists() else None
    return render_template("lab.html", page="lab", results=results)


@pages.get("/settings")
def settings():
    hours = defaultdict(list)
    for w in store.windows():
        hours[w.weekday].append([w.start, w.end])
    bind = Session.get_bind()
    return render_template("settings.html", page="settings", hours=[hours[i] for i in range(7)],
                           database={"mysql": "MySQL", "mariadb": "MariaDB", "sqlite": "SQLite"}.get(bind.dialect.name, bind.dialect.name))


@pages.get("/calendar.ics")
def calendar():
    def text(v: str) -> str:
        return v.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dogear//Study planner//EN"]
    for b in store.blocks(date.today(), statuses=("planned",)):
        start = datetime.combine(b.day, datetime.min.time()) + timedelta(minutes=b.start)
        lines += ["BEGIN:VEVENT", f"UID:dogear-{b.id}@local", f"DTSTAMP:{stamp}", f"DTSTART:{start:%Y%m%dT%H%M%S}",
                  f"DTEND:{start + timedelta(minutes=b.minutes):%Y%m%dT%H%M%S}", f"SUMMARY:{text(b.topic.name)}",
                  f"DESCRIPTION:{text(b.topic.subject.name + ', ' + b.kind)}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return Response("\r\n".join(lines) + "\r\n", mimetype="text/calendar",
                    headers={"Content-Disposition": "attachment; filename=study-plan.ics"})
