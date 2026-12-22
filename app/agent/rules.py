"""
The coach without a language model: simple patterns that pick the same tools.
Covers the common requests and says plainly what it cannot do.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.services import store

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
TIME = r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?"


def minutes(text: str) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(text).strip())
    if not m or int(m[1]) > 24 or int(m[2]) > 59:
        return None
    return int(m[1]) * 60 + int(m[2])


def _time(h: str, m: str | None, half: str | None, evening: bool = True) -> str:
    hour = int(h)
    if half == "pm" and hour < 12:
        hour += 12
    elif half == "am" and hour == 12:
        hour = 0
    elif not half and evening and hour < 12 and hour != 0:
        hour += 12  # "after 9" in a study chat nearly always means the evening
    return f"{min(hour, 23):02d}:{int(m or 0):02d}"


def find(text: str, items: list):
    """Best match of an item name (or subject code) inside some text."""
    low = text.lower()
    hits = [i for i in items if i.name.lower() in low
            or (getattr(i, "code", "") and re.search(rf"\b{re.escape(i.code.lower())}\b", low))]
    if hits:
        return max(hits, key=lambda i: len(i.name))
    words = set(re.findall(r"[a-z]{4,}", low))
    scored = [(len(words & set(re.findall(r"[a-z]{4,}", i.name.lower()))), i) for i in items]
    best = max(scored, key=lambda p: p[0], default=(0, None))
    return best[1] if best[0] else None


def _call(name: str, **args) -> dict:
    return {"name": name, "args": args, "id": uuid.uuid4().hex[:12]}


def _dates(low: str) -> dict:
    if "tomorrow" in low:
        return {"on_date": (date.today() + timedelta(1)).isoformat()}
    if "today" in low or "tonight" in low:
        return {"on_date": date.today().isoformat()}
    days = [d for d in DAYS if d[:-3] in low and re.search(rf"\b{d[:3]}\w*day", low)]
    if "weekday" in low:
        days = DAYS[:5]
    if "weekend" in low:
        days = DAYS[5:]
    if days:
        every = re.search(r"every|each|always|days\b", low)
        if every:
            return {"weekdays": days}
        ahead = (DAYS.index(days[0]) - date.today().weekday()) % 7
        return {"on_date": (date.today() + timedelta(ahead)).isoformat()}
    return {}


def plan_calls(text: str) -> list[dict]:
    low = text.lower()
    clean = text.strip().rstrip(".")[:200]
    negative = re.search(r"can'?t|cannot|can not|don'?t|won'?t|not able|unavailable|busy|no study|free (up|on)|travel|wedding|away", low)
    span = re.search(rf"(?:between|from)\s+{TIME}\s*(?:and|to|-|till|until)\s*{TIME}", low)
    after = re.search(rf"(?:after|past)\s+{TIME}", low)
    before = re.search(rf"before\s+{TIME}", low)
    when = _dates(low)
    if negative and (span or after or before or when):
        args = {"reason": clean} | when
        if span:
            args |= {"start": _time(*span.group(1, 2, 3), evening=span[6] != "am"),
                     "end": _time(*span.group(4, 5, 6))}
        elif after:
            args |= {"start": _time(*after.group(1, 2, 3))}
        elif before:
            args |= {"end": _time(*before.group(1, 2, 3), evening=False)}
        return [_call("keep_time_free", **args), _call("replan", reason=clean)]
    limit = re.search(r"(\d{2,3})[\s-]*min", low)
    if limit and re.search(r"focus|session|longer|more than|max|at a time|shorter|concentrate", low):
        return [_call("remember_preference", text=clean, max_session_minutes=int(limit[1])),
                _call("replan", reason=clean)]
    best = re.search(r"(?:best|better|prefer|focus|sharp|productive).*?(morning|afternoon|evening|night)", low)
    if best:
        part = "late night" if best[1] == "night" else best[1]
        return [_call("remember_preference", text=clean, best_time=part), _call("replan", reason=clean)]
    if re.search(r"focus (more )?on|prioriti[sz]e|more time (for|on)|worried about|struggling with", low):
        subject = find(low, store.subjects())
        if not subject:
            topic = find(low, store.topics())
            subject = topic.subject if topic else None
        if subject:
            return [_call("remember_preference", text=clean, focus_subject=subject.name),
                    _call("replan", reason=clean)]
    if low.startswith("why") or " why " in low:
        upcoming = store.blocks(date.today(), date.today() + timedelta(7), ("planned",))
        topic = find(low, store.topics())
        hit = next((b for b in upcoming if not topic or b.topic_id == topic.id), None)
        return [_call("explain_session", session_id=hit.id if hit else 0)]
    if re.search(r"re-?plan|reschedul|new plan|fix my plan|behind|catch up|missed", low):
        return [_call("replan", reason=clean)]
    if re.search(r"progress|ready|readiness|how am i|on track|weak", low):
        return [_call("get_progress")]
    if re.search(r"week|next (few|\d) days", low):
        return [_call("get_schedule", days=7)]
    if re.search(r"today|now|next|schedule|timetable|plan|study", low):
        return [_call("get_schedule", days=1)]
    if re.search(r"remember", low):
        return [_call("remember_preference", text=re.sub(r"(?i)^.*?remember( that)?\s*", "", clean) or clean)]
    return []


def respond(text: str, messages: list, has_key: bool) -> AIMessage:
    turn = []
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            break
        turn.append(m)
    results = [m for m in reversed(turn) if isinstance(m, ToolMessage)]
    if not results:
        calls = plan_calls(text)
        if calls:
            return AIMessage("", tool_calls=calls)
        if has_key:
            return AIMessage("Gemini did not answer just now. Check the key and quota in Settings, then try again.")
        return AIMessage("I can't answer that without a Gemini key. I can still show or change your timetable, "
                         "check progress, or remember a rule such as \"I can't study after 9pm\".")
    parts = []
    for r in results:
        body = r.content
        if r.name == "get_schedule":
            rows = [re.sub(r"^\[\d+\] ", "", line) for line in body.splitlines()]
            rows = [re.sub(r", (learn|review|practice), (\w+)\)$", r", \2)", row) for row in rows]
            body = "Here is your timetable:\n" + "\n".join(rows) if len(rows) > 1 or "min" in body else body
        parts.append(body)
    return AIMessage("\n\n".join(parts))
