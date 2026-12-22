"""Pages and endpoints."""

import json
from datetime import date, timedelta

import pytest

from app.db import Session
from app.models import Card, Quiz, Topic
from app.services import store, study

PAGES = ["/", "/plan", "/plan?week=2020-01-01", "/plan?week=x", "/subjects", "/practice", "/cards", "/coach", "/memory", "/agent",
         "/progress", "/lab", "/settings", "/setup", "/health", "/calendar.ics"]
HOURS = [[[1020, 1200]]] * 7


def setup_data(**extra):
    return {"name": "A", "hours": HOURS, "subjects": [{"name": "Maths", "exam_date": (date.today() + timedelta(10)).isoformat(),
                                                       "topics": [{"name": "Limits"}, {"name": "Integrals", "builds_on": "Limits"}]}]} | extra


@pytest.mark.parametrize("path", PAGES)
def test_pages_load(full, path):
    assert full.get(path).status_code == 200


def test_pages_work_with_almost_no_data(client):
    assert client.get("/").headers["Location"] == "/setup"
    assert client.post("/api/setup", json=setup_data()).status_code == 200
    for path in PAGES + [f"/subjects/{store.subjects()[0].id}"]:
        assert client.get(path).status_code == 200, path
    events = [json.loads(x) for x in client.post("/api/agent/replan", json={}).text.splitlines()]
    assert events[-1]["status"] == "active"
    assert store.blocks(date.today(), statuses=("planned",))


@pytest.mark.parametrize("bad", [{"subjects": []}, {"hours": [[]] * 7}, {"hours": [[[900, 800]]] * 7}, {"max_block": "x"},
                                 {"subjects": [{"name": "M", "exam_date": "2020-01-01", "topics": [{"name": "T"}]}]}])
def test_setup_explains_mistakes(client, bad):
    r = client.post("/api/setup", json=setup_data(**bad))
    assert r.status_code == 400 and r.json["error"]


def test_finishing_a_session_updates_mastery(full):
    b = store.blocks(date.today(), statuses=("planned",))[-1]
    r = full.post(f"/api/blocks/{b.id}/finish", json={"minutes": 40, "confidence": 4, "note": "<b>x</b>"})
    assert r.status_code == 200 and r.json["after"] > r.json["before"]
    assert full.post(f"/api/blocks/{b.id}/finish", json={"minutes": 40, "confidence": 4}).status_code == 400


def test_moving_onto_another_session_is_refused(full):
    day = date.today() + timedelta(4)
    a, b = store.blocks(day, statuses=("planned",))[:2]
    r = full.post(f"/api/blocks/{a.id}/move", json={"day": b.day.isoformat(), "start": b.start})
    assert r.status_code == 409 and "overlaps" in r.json["error"]


def test_quiz_is_marked_on_the_server(full):
    t = next(t for t in store.topics() if t.name == "Normalisation")
    qid = full.post("/api/quiz", json={"topic_id": t.id}).json["id"]
    page = full.get(f"/quiz/{qid}").text
    q = Session.get(Quiz, qid)
    assert q.items[0]["explanation"] not in page  # answers never reach the browser early
    r = full.post(f"/api/quiz/{qid}", json={"answers": [i["answer"] for i in q.items]})
    assert r.json["score"] == r.json["total"] and r.json["after"] > r.json["before"]


def test_question_bank_is_well_formed():
    for topic, data in study.bank().items():
        for q in data["quiz"]:
            assert len(set(q["options"])) == 4 and 0 <= q["answer"] < 4 and q["explanation"], topic


def test_card_spacing_grows_and_resets(full):
    c = Session.query(Card).first()
    gaps = []
    for _ in range(4):
        study.grade_card(c, 2)
        gaps.append(c.interval)
    assert gaps == sorted(set(gaps))
    study.grade_card(c, 0)
    assert c.interval == 0 and c.due == date.today()


def test_syllabus_without_a_model(client):
    r = client.post("/api/syllabus", json={"subject": "S", "text": "UNIT 1: Limits, Continuity (6 hours)\nModule 2 - Fourier transform; Laplace"})
    assert [t["name"] for t in r.json["topics"]] == ["Limits", "Continuity", "Fourier transform", "Laplace"]
    assert client.post("/api/syllabus", json={"text": " "}).status_code == 400


def test_topics_cannot_wait_for_each_other(full):
    t = next(t for t in store.topics() if t.prereq_id)
    r = full.patch(f"/api/topics/{t.prereq_id}", json={"prereq_id": t.id})
    assert r.status_code == 400
    assert Session.get(Topic, t.prereq_id).prereq_id != t.id


def test_deleting_a_subject_and_a_prerequisite(full):
    t = next(t for t in store.topics() if t.prereq_id)
    assert full.delete(f"/api/topics/{t.prereq_id}").status_code == 200
    assert full.delete(f"/api/subjects/{store.subjects()[-1].id}").status_code == 200
    assert full.get("/progress").status_code == 200
    assert full.post("/api/agent/replan", json={}).status_code == 200


def test_other_sites_cannot_make_changes(full):
    assert full.post("/api/clear", headers={"Origin": "https://evil.example"}).status_code == 403
    assert store.student()


def test_names_are_escaped(client):
    data = setup_data(name="<script>alert(1)</script>")
    client.post("/api/setup", json=data)
    assert "<script>alert(1)" not in client.get("/").text
