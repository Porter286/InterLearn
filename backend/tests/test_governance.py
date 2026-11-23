from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from secrets import token_urlsafe

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.db import get_session
from app.main import app
from app.models import Course, CourseMembership, User
from app.seed import seed_demo

DB = "/api/courses/SOE206TC"
ML = "/api/courses/AIP202TC"
DEMO_PASSWORD = token_urlsafe(24)
NEW_TOPIC = dict(slug="index-selection", title="Index selection", definition="Choosing a useful index.",
                 description="Compare query plans.", position=5)


def node(client, base, slug):
    return next(item for item in client.get(base + "/graph").json()["nodes"] if item["slug"] == slug)


def cross_change(client):
    return {"source_topic_id": node(client, DB, "sql-join")["id"],
            "target_topic_id": node(client, ML, "linear-regression")["id"],
            "relation_type": "RELATED_TO", "explanation": "Joined observations can feed the model."}


def submit(client, kind, change, course=DB):
    response = client.post(course + "/proposals", json={"kind": kind, "change": change,
                                                        "rationale": "Connect two parts of the learning material."})
    assert response.status_code == 201, response.text
    return response.json()


def review(client, proposal, code, decision="APPROVED"):
    return client.post(f"/api/proposals/{proposal['id']}/reviews/{code}",
                       json={"decision": decision, "comment": "Scope reviewed."})


def test_student_cross_course_publication_is_atomic_and_idempotent(client, account):
    account("maya")
    change = cross_change(client)
    proposal = submit(client, "CREATE_RELATIONSHIP", change)
    assert proposal["status"] == "PENDING"
    assert [item["course_code"] for item in proposal["approvals"]] == ["AIP202TC", "SOE206TC"]
    assert review(client, proposal, "SOE206TC").status_code == 403
    account("lin")
    assert client.post(DB + "/relationships", json=change).status_code == 403
    first = review(client, proposal, "SOE206TC")
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "PARTIALLY_APPROVED"
    assert len(client.get(DB + "/graph").json()["edges"]) == 2
    assert review(client, proposal, "SOE206TC").json()["status"] == "PARTIALLY_APPROVED"
    account("chen")
    final = review(client, proposal, "AIP202TC")
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "APPROVED"
    assert review(client, proposal, "AIP202TC").json() == final.json()
    edge_id = final.json()["outcome"]["relationship_id"]
    assert sum(edge["id"] == edge_id for edge in client.get(DB + "/graph").json()["edges"]) == 1
    assert sum(edge["id"] == edge_id for edge in client.get(ML + "/graph").json()["edges"]) == 1
    assert [line["action"] for line in client.get(ML + "/audit").json()][:2] == [
        "PROPOSAL_PUBLISHED", "PROPOSAL_REVIEWED",
    ]


def test_teacher_origin_and_two_explicit_scopes_even_for_the_same_reviewer(client, account, db):
    actor = account("lin")
    ml_course = db.scalar(select(Course).where(Course.code == "AIP202TC"))
    db.get(CourseMembership, (actor.id, ml_course.id)).role = "TEACHER"
    db.commit()
    proposal = submit(client, "CREATE_RELATIONSHIP", cross_change(client))
    assert proposal["status"] == "PARTIALLY_APPROVED"
    assert [item["decision"] for item in proposal["approvals"]] == [None, "APPROVED"]
    assert review(client, proposal, "SOE206TC").json()["status"] == "PARTIALLY_APPROVED"
    result = review(client, proposal, "AIP202TC").json()
    assert result["status"] == "APPROVED"
    assert result["approvals"][0]["reviewer"] == result["approvals"][1]["reviewer"]


def test_topic_creation_and_edit_are_reviewed_and_versioned(client, account):
    account("maya")
    created = submit(client, "CREATE_TOPIC", NEW_TOPIC)
    target = node(client, DB, "sql-join")
    update = submit(client, "UPDATE_TOPIC", {"topic_id": target["id"], "definition": "New reviewed definition"})
    assert client.get(DB + "/topics/index-selection").status_code == 404
    assert client.get(DB + "/topics/sql-join").json()["definition"] != "New reviewed definition"
    account("lin")
    assert review(client, created, "SOE206TC").json()["status"] == "APPROVED"
    assert review(client, update, "SOE206TC").json()["status"] == "APPROVED"
    history = client.get(DB + "/topics/sql-join/history").json()
    assert [version["version"] for version in history] == [2, 1]
    assert history[0]["proposal_id"] == update["id"]
    assert history[0]["definition"] == "New reviewed definition"
    assert history[1]["definition"] != "New reviewed definition"


def test_rejection_and_staleness_never_overwrite_official_state(client, account):
    account("maya")
    denied = submit(client, "CREATE_RELATIONSHIP", cross_change(client))
    old = node(client, DB, "sql-join")
    stale = submit(client, "UPDATE_TOPIC", {"topic_id": old["id"], "title": "Proposed alternative"})
    account("lin")
    assert review(client, denied, "SOE206TC", "REJECTED").json()["status"] == "REJECTED"
    assert len(client.get(DB + "/graph").json()["edges"]) == 2
    fields = {key: old[key] for key in ("title", "definition", "position")}
    fields["description"] = "Contemporary direct teacher edit."
    assert client.put(DB + "/topics/sql-join", json=fields).status_code == 200
    result = review(client, stale, "SOE206TC").json()
    assert result["status"] == "STALE" and result["outcome_reason"]
    assert client.get(DB + "/topics/sql-join").json()["description"] == fields["description"]


def test_relationship_update_and_resource_recommendation_use_the_same_review_protocol(client, account):
    account("maya")
    graph = client.get(DB + "/graph").json()
    existing = next(item for item in graph["edges"] if item["relation_type"] == "PREREQUISITE_OF")
    fields = {key: existing[key] for key in ("source_topic_id", "target_topic_id", "relation_type")}
    update = submit(client, "UPDATE_RELATIONSHIP", {
        **fields, "relationship_id": existing["id"], "explanation": "Approved elaboration.",
    })
    resource = submit(client, "RESOURCE_RECOMMENDATION", {
        "topic_id": node(client, DB, "sql-join")["id"], "rationale": "Useful SQL reference.",
        "external": {"title": "SQL guide", "kind": "WEBSITE", "source_url": "https://example.org/sql"},
    })
    assert client.get(DB + "/topics/sql-join/resources").json() == []
    account("lin")
    assert review(client, update, "SOE206TC").json()["status"] == "APPROVED"
    assert review(client, resource, "SOE206TC").json()["status"] == "APPROVED"
    assert client.get(DB + "/topics/sql-join/resources").json()[0]["proposal_id"] == resource["id"]


@pytest.mark.parametrize("kind", ["duplicate", "cycle"])
def test_failed_final_publication_rolls_back_review_and_graph(client, account, kind):
    account("maya")
    graph = client.get(DB + "/graph").json()
    base = next(edge for edge in graph["edges"] if edge["relation_type"] == "PREREQUISITE_OF")
    source, target = base["source_topic_id"], base["target_topic_id"]
    if kind == "cycle":
        source, target = target, source
    proposal = submit(client, "CREATE_RELATIONSHIP", {"source_topic_id": source, "target_topic_id": target,
                      "relation_type": "PREREQUISITE_OF", "explanation": "Competing relationship."})
    account("lin")
    assert review(client, proposal, "SOE206TC").status_code == 409
    result = client.get(f"/api/proposals/{proposal['id']}").json()
    assert result["status"] == "PENDING"
    assert result["approvals"][0]["decision"] is None
    result_graph = client.get(DB + "/graph").json()
    assert result_graph["edges"] == graph["edges"]


def test_parallel_course_approvals_publish_once(isolated_database):
    connection, _ = isolated_database
    with connection.begin():
        schema = connection.scalar(text("SELECT current_schema()"))
        quoted_schema = connection.dialect.identifier_preparer.quote(schema)
        with Session(bind=connection, join_transaction_mode="create_savepoint") as setup:
            seed_demo(setup)
            password_hash = hash_password(DEMO_PASSWORD)
            for user in setup.scalars(select(User)):
                user.demo_password_hash = password_hash
            setup.commit()

    def sessions():
        with Session(connection.engine) as session:
            # Persist this setting on each newly checked-out connection for the request transaction.
            session.execute(text(f"SET LOCAL search_path TO {quoted_schema}"))
            yield session

    app.dependency_overrides[get_session] = sessions
    barrier = Barrier(2, timeout=10)
    try:
        with TestClient(app) as student, TestClient(app) as first, TestClient(app) as second:
            for client, name in [(student, "maya"), (first, "lin"), (second, "chen")]:
                login = client.post("/api/auth/login", json={"email": f"{name}@interlearn.example",
                                                             "password": DEMO_PASSWORD})
                assert login.status_code == 200, login.text
            proposal = submit(student, "CREATE_RELATIONSHIP", cross_change(student))

            def approve(client, course):
                barrier.wait()
                return review(client, proposal, course)

            with ThreadPoolExecutor(max_workers=2) as executor:
                a = executor.submit(approve, first, "SOE206TC")
                b = executor.submit(approve, second, "AIP202TC")
                results = [a.result(15), b.result(15)]
            assert [item.status_code for item in results] == [200, 200]
            assert {item.json()["status"] for item in results} == {"PARTIALLY_APPROVED", "APPROVED"}
            graph = student.get(DB + "/graph").json()
            assert len(graph["edges"]) == 3
    finally:
        app.dependency_overrides.clear()
