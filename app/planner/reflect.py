"""
Learning about the student from what actually happened.

`reflect` looks at finished and missed sessions and returns patterns. Every
pattern needs a minimum number of sessions behind it and carries its evidence,
so the Memory page can show why the agent believes it.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.planner.core import DAYPARTS, Effects, daypart

PACE_SAMPLES = 3
SLOT_SAMPLES = 4


@dataclass
class Session:
    subject_id: int
    start: int
    planned: int
    actual: int          # 0 when missed
    done: bool
    kind: str = "learn"


def reflect(sessions: list[Session], names: dict[int, str]) -> list[dict]:
    found = []
    if not sessions:
        return found

    # Pace: how long work really takes compared with the plan.
    for sid, name in names.items():
        rows = [s for s in sessions if s.subject_id == sid and s.done and s.kind != "review" and s.planned]
        if len(rows) < PACE_SAMPLES:
            continue
        ratio = sum(s.actual for s in rows) / sum(s.planned for s in rows)
        if abs(ratio - 1) >= 0.12:
            factor = round(min(max(ratio, 0.6), 1.8), 2)
            pct = abs(round((factor - 1) * 100))
            word = "longer" if factor > 1 else "less time"
            found.append({
                "key": f"pace:{sid}", "kind": "pace",
                "text": f"{name} takes you about {pct}% {word} than planned.",
                "effect": {"type": "pace", "subject_id": sid, "factor": factor},
                "evidence": f"{len(rows)} finished sessions",
            })

    # Time of day: when sessions get finished and when they get skipped.
    rates = {}
    for part in DAYPARTS:
        rows = [s for s in sessions if daypart(s.start) == part]
        if len(rows) >= SLOT_SAMPLES:
            rates[part] = (sum(s.done for s in rows) / len(rows), len(rows))
    if len(rates) > 1:
        top = max(rates, key=lambda p: rates[p][0])
        low = min(rates, key=lambda p: rates[p][0])
        if rates[top][0] >= 0.7 and rates[top][0] - rates[low][0] >= 0.2:
            found.append({
                "key": "best_time", "kind": "rhythm",
                "text": f"You finish most of your {top} sessions, so hard topics go there.",
                "effect": {"type": "best", "daypart": top},
                "evidence": f"{rates[top][0]:.0%} of {rates[top][1]} {top} sessions done",
            })
        if rates[low][0] <= 0.35:
            start, end = DAYPARTS[low]
            found.append({
                "key": "weak_time", "kind": "rhythm",
                "text": f"{low.capitalize()} sessions rarely happen, so that time stays free when there is slack.",
                "effect": {"type": "weak", "start": start, "end": end},
                "evidence": f"{rates[low][0]:.0%} of {rates[low][1]} {low} sessions done",
            })

    # Session length: whether long sessions survive.
    long = [s for s in sessions if s.planned > 40]
    short = [s for s in sessions if s.planned <= 40]
    if len(long) >= SLOT_SAMPLES and len(short) >= SLOT_SAMPLES:
        a = sum(s.done for s in long) / len(long)
        b = sum(s.done for s in short) / len(short)
        if b - a >= 0.2:
            found.append({
                "key": "max_block", "kind": "rhythm",
                "text": "Shorter sessions work better for you, so sessions stay at 40 minutes or less.",
                "effect": {"type": "max_block", "minutes": 40},
                "evidence": f"{b:.0%} of short and {a:.0%} of long sessions done",
            })
    return found


def build_effects(memories: list[dict], max_block: int = 50, load: float = 0.85) -> Effects:
    """
    Turn memories into planner settings. Things the student said come first,
    then things the agent noticed, then older items.
    """
    e = Effects(max_block=max_block, load=load)
    ranked = sorted(memories, key=lambda m: (not m.get("pinned"), m.get("source") != "you",
                                             -m.get("weight", 1.0)))
    best_from_you = max_from_you = False
    for m in ranked:
        fx = m.get("effect") or {}
        yours = m.get("source") == "you"
        kind = fx.get("type")
        if kind == "pace":
            e.pace.setdefault(fx["subject_id"], fx["factor"])
        elif kind == "boost":
            e.boost.setdefault(fx["subject_id"], fx["factor"])
        elif kind == "weak":
            # Never let a noticed pattern override the time the student asked for.
            if not (e.best and DAYPARTS[e.best] == (fx["start"], fx["end"])):
                e.weak = {"start": fx["start"], "end": fx["end"]}
        elif kind == "avoid":
            e.avoid.append({k: fx.get(k) for k in ("start", "end", "weekdays", "date")
                            if fx.get(k) is not None})
        elif kind == "best" and not best_from_you:
            if e.best is None or yours:
                e.best = fx["daypart"]
            best_from_you = best_from_you or yours
        elif kind == "max_block" and not max_from_you:
            e.max_block = max(20, min(fx["minutes"], 120))
            max_from_you = yours
    return e
