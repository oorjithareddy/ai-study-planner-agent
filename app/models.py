"""MySQL tables. One student per install, so there are no accounts."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Student(Base):
    __tablename__ = "student"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    max_block: Mapped[int] = mapped_column(Integer, default=50)
    load: Mapped[float] = mapped_column(Float, default=0.85)
    # "ask" shows every new plan for approval, "auto" applies it straight away.
    replan_mode: Mapped[str] = mapped_column(String(8), default="ask")
    is_demo: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Subject(Base):
    __tablename__ = "subject"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(20), default="")
    color: Mapped[str] = mapped_column(String(12), default="yellow")
    exam_date: Mapped[date] = mapped_column(Date)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    topics: Mapped[list[Topic]] = relationship(back_populates="subject", cascade="all, delete-orphan",
                                               order_by="Topic.position")


class Topic(Base):
    __tablename__ = "topic"
    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(160))
    unit: Mapped[str] = mapped_column(String(120), default="")
    est_minutes: Mapped[int] = mapped_column(Integer, default=90)
    difficulty: Mapped[int] = mapped_column(Integer, default=3)
    mastery: Mapped[float] = mapped_column(Float, default=0.0)
    stability: Mapped[float] = mapped_column(Float, default=4.0)
    last_studied: Mapped[date | None] = mapped_column(Date)
    prereq_id: Mapped[int | None] = mapped_column(ForeignKey("topic.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    subject: Mapped[Subject] = relationship(back_populates="topics")
    blocks: Mapped[list[Block]] = relationship(back_populates="topic", cascade="all, delete-orphan")
    cards: Mapped[list[Card]] = relationship(back_populates="topic", cascade="all, delete-orphan")
    quizzes: Mapped[list[Quiz]] = relationship(back_populates="topic", cascade="all, delete-orphan")


class Availability(Base):
    __tablename__ = "availability"
    id: Mapped[int] = mapped_column(primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer)
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)


class Plan(Base):
    __tablename__ = "plan"
    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(10), default="proposed")  # proposed, active, archived, declined
    trigger: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    changes: Mapped[list] = mapped_column(JSON, default=list)
    issues: Mapped[list] = mapped_column(JSON, default=list)
    memory_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    blocks: Mapped[list[Block]] = relationship(back_populates="plan")


class Block(Base):
    __tablename__ = "block"
    __table_args__ = (Index("ix_block_day_status", "day", "status"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plan.id", ondelete="SET NULL"))
    topic_id: Mapped[int] = mapped_column(ForeignKey("topic.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    start: Mapped[int] = mapped_column(Integer)
    minutes: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10), default="learn")
    # proposed, planned, done, missed, replaced
    status: Mapped[str] = mapped_column(String(10), default="planned")
    actual_minutes: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="")
    pinned: Mapped[bool] = mapped_column(default=False)  # moved by hand, so replanning leaves it alone
    why: Mapped[dict] = mapped_column(JSON, default=dict)
    topic: Mapped[Topic] = relationship(back_populates="blocks")
    plan: Mapped[Plan | None] = relationship(back_populates="blocks")

    @property
    def end(self) -> int:
        return self.start + self.minutes


class Memory(Base):
    __tablename__ = "memory"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str | None] = mapped_column(String(80), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="note")   # pace, rhythm, rule, focus, note
    source: Mapped[str] = mapped_column(String(10), default="you")  # you, noticed
    text: Mapped[str] = mapped_column(String(400))
    evidence: Mapped[str] = mapped_column(String(200), default="")
    effect: Mapped[dict | None] = mapped_column(JSON)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    pinned: Mapped[bool] = mapped_column(default=False)
    # Forgotten patterns stay as "muted" so the agent does not learn them again.
    status: Mapped[str] = mapped_column(String(8), default="active")
    uses: Mapped[int] = mapped_column(Integer, default=0)
    last_used: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Quiz(Base):
    __tablename__ = "quiz"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topic.id", ondelete="CASCADE"))
    items: Mapped[list] = mapped_column(JSON)
    answers: Mapped[list | None] = mapped_column(JSON)
    score: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(10), default="gemini")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    topic: Mapped[Topic] = relationship(back_populates="quizzes")


class Card(Base):
    __tablename__ = "card"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topic.id", ondelete="CASCADE"))
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    interval: Mapped[int] = mapped_column(Integer, default=0)
    due: Mapped[date] = mapped_column(Date, default=date.today)
    reps: Mapped[int] = mapped_column(Integer, default=0)
    topic: Mapped[Topic] = relationship(back_populates="cards")


class Message(Base):
    __tablename__ = "message"
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    steps: Mapped[list] = mapped_column(JSON, default=list)
    plan_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class AgentRun(Base):
    __tablename__ = "agent_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    graph: Mapped[str] = mapped_column(String(12))  # planner, coach
    trigger: Mapped[str] = mapped_column(String(200), default="")
    outcome: Mapped[str] = mapped_column(String(200), default="")
    steps: Mapped[list] = mapped_column(JSON, default=list)
    ms: Mapped[int] = mapped_column(Integer, default=0)
    model: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
