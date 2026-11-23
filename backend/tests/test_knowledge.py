import pytest
from sqlalchemy import select

from app.auth import hash_password
from app.collaboration_models import TopicVersion
from app.models import Course, CourseMembership, CourseTopic, User, TopicRelationship

BASE = "/api/courses/SOE206TC"
TOPIC = {
    "slug": "index-selection", "title": "Index Selection", "definition": "Choosing a query index.",
    "description": "Inspect the execution plan and the benefits of an index.", "position": 5,
}
PASSWORD = "integration-test-password"


@pytest.fixture
def login(client, db):
    def sign_in(name="lin"):
        email = f"{name}@interlearn.example"
        user = db.scalar(select(User).where(User.email == email))
        user.demo_password_hash = hash_password(PASSWORD)
        db.commit()
        response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert response.status_code == 200
        return response.json()
    return sign_in


def graph_nodes(client):
    return {node["slug"]: node["id"] for node in client.get(BASE + "/graph").json()["nodes"]}


def relationship(nodes, source, target, kind="RELATED_TO"):
    return {
        "source_topic_id": nodes[source], "target_topic_id": nodes[target],
        "relation_type": kind, "explanation": "An example connection for integration testing.",
    }


def test_graph_includes_local_topics_and_connected_external_topics(client):
    response = client.get("/api/courses/SOE206TC/graph")
    assert response.status_code == 200
    graph = response.json()
    assert graph["course"]["code"] == "SOE206TC"
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert sum(node["course_code"] == "SOE206TC" for node in nodes.values()) == 4
    assert {node["slug"] for node in nodes.values() if node["course_code"] == "AIP202TC"} == {
        "data-preprocessing",
    }
    external = next(edge for edge in graph["edges"] if edge["is_example"])
    assert {nodes[external[key]]["slug"] for key in ("source_topic_id", "target_topic_id")} == {
        "sql-join", "data-preprocessing",
    }


def test_graph_distinguishes_empty_course_from_missing_course(client, db):
    db.add(Course(code="EMPTY101", title="Empty course", description="No topics yet."))
    db.commit()
    assert client.get("/api/courses/EMPTY101/graph").json() == {
        "course": {"code": "EMPTY101", "title": "Empty course"}, "nodes": [], "edges": [],
    }
    assert client.get("/api/courses/UNKNOWN/graph").status_code == 404


def test_teacher_creates_and_updates_topic_visible_in_graph(client, login):
    assert login()["teacher_courses"] == ["SOE206TC"]
    response = client.post(BASE + "/topics", json=TOPIC)
    assert response.status_code == 201
    assert graph_nodes(client)[TOPIC["slug"]] == response.json()["id"]
    fields = {field: value for field, value in TOPIC.items() if field != "slug"}
    update = client.put(BASE + "/topics/index-selection", json={**fields, "title": "Index Planning"})
    assert update.status_code == 200
    assert client.get(BASE + "/topics/index-selection").json()["title"] == "Index Planning"


def test_teacher_removes_topic_from_course_and_graph_preserving_history(client, login, db):
    url = BASE + "/topics/index-selection"
    assert client.delete(url).status_code == 401
    login()
    created = client.post(BASE + "/topics", json={**TOPIC, "teaching_weeks": [0, 2]}).json()
    for member in ("maya", "chen"):
        login(member)
        assert client.delete(url).status_code == 403
    login()
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.delete(url).status_code == 404
    assert "index-selection" not in graph_nodes(client)
    assert client.get(BASE + "/topics?week=2").json() == []
    assert client.get(BASE).json()["topic_count"] == 4
    catalogue = client.get("/api/courses").json()
    assert next(course for course in catalogue if course["code"] == "SOE206TC")["topic_count"] == 4
    assert db.get(CourseTopic, created["id"]).deleted_at is not None
    assert db.get(TopicVersion, (created["id"], 1)).title == TOPIC["title"]
    actions = client.get(BASE + "/audit").json()
    removed = next(event for event in actions if event["action"] == "TOPIC_REMOVED")
    assert removed["entity_id"] == created["id"]
    assert removed["details"]["before"]["teaching_weeks"] == [0, 2]
    fields = relationship({**graph_nodes(client), TOPIC["slug"]: created["id"]}, TOPIC["slug"], "sql-join")
    assert client.post(BASE + "/relationships", json=fields).status_code == 404


@pytest.mark.parametrize("dependency", ["knowledge relationships", "questions", "recommended resources", "pending contributions"])
def test_topic_removal_protects_existing_dependencies(client, login, dependency):
    login()
    path = BASE + "/topics/" + TOPIC["slug"]
    topic = client.post(BASE + "/topics", json=TOPIC)
    assert topic.status_code == 201, topic.text
    if dependency == "knowledge relationships":
        response = client.post(BASE + "/relationships", json=relationship(graph_nodes(client), TOPIC["slug"], "sql-join"))
    elif dependency == "questions":
        login("maya")
        response = client.post(path + "/questions", json={"title": "Existing question", "body": "Keep this question."})
        login()
    elif dependency == "recommended resources":
        response = client.post(path + "/resources", json={
            "external": {"kind": "WEBSITE", "title": "Linked resource", "source_url": "https://example.org/"},
        })
    else:
        login("maya")
        response = client.post(BASE + "/proposals", json={
            "kind": "UPDATE_TOPIC", "change": {"topic_id": topic.json()["id"], "title": "Suggested title"},
            "rationale": "A proposed change for review.",
        })
        login()
    assert response.status_code == 201, response.text
    removal = client.delete(path)
    assert removal.status_code == 409 and dependency in removal.json()["detail"]
    assert client.get(path).json()["title"] == TOPIC["title"]
    assert not any(event["action"] == "TOPIC_REMOVED" for event in client.get(BASE + "/audit").json())


@pytest.mark.parametrize("changes", [{"slug": "sql-join"}, {"title": "  sql\tJOIN  "}])
def test_duplicate_topic_rejected_and_transaction_leaves_graph_intact(client, login, changes):
    login()
    before = graph_nodes(client)
    assert client.post(BASE + "/topics", json={**TOPIC, **changes}).status_code == 409
    assert graph_nodes(client) == before
    assert client.post(BASE + "/topics", json=TOPIC).status_code == 201


@pytest.mark.parametrize(("name", "course"), [
    ("maya", "SOE206TC"), ("chen", "SOE206TC"), ("lin", "AIP202TC"),
])
def test_write_requires_teacher_membership_in_the_requested_course(client, login, name, course):
    login(name)
    assert client.post(f"/api/courses/{course}/topics", json=TOPIC).status_code == 403


def test_headers_and_forged_cookie_cannot_enable_writes(client):
    refused = client.post(BASE + "/topics", json=TOPIC, headers={
        "X-User-Id": "1", "X-Role": "teacher", "Cookie": "interlearn_session=1.fake.signature",
    })
    assert refused.status_code == 401
    nodes = graph_nodes(client)
    assert client.post(BASE + "/relationships",
                       json=relationship(nodes, "sql-join", "normalisation")).status_code == 401


def test_login_rejects_bad_password_and_clears_session_on_logout(client, login):
    assert client.post("/api/auth/login", json={"email": "lin@interlearn.example",
                                                "password": "wrong password"}).status_code == 401
    login()
    assert client.get("/api/auth/session").json()["email"] == "lin@interlearn.example"
    assert client.post(BASE + "/topics", json=TOPIC, headers={"Origin": "https://example.com"}).status_code == 403
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/session").json() is None
    assert client.post(BASE + "/topics", json=TOPIC).status_code == 401


def test_teacher_creates_edits_and_deletes_local_relationship(client, login):
    login()
    fields = relationship(graph_nodes(client), "sql-join", "normalisation")
    response = client.post(BASE + "/relationships", json=fields)
    assert response.status_code == 201
    edge_id = response.json()["id"]
    url = f"{BASE}/relationships/{edge_id}"
    updated = client.put(url, json={**fields, "relation_type": "PART_OF", "explanation": "Updated example"})
    assert updated.status_code == 200
    links = client.get(BASE + "/topics/sql-join").json()["connections"]
    assert any(link["relation_type"] == "PART_OF" and link["explanation"] == "Updated example" for link in links)
    assert client.delete(url).status_code == 204
    assert all(edge["id"] != edge_id for edge in client.get(BASE + "/graph").json()["edges"])


@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_related_pair_rejected_in_either_order(client, login, reverse):
    login()
    nodes = graph_nodes(client)
    first, second = "sql-join", "normalisation"
    url = BASE + "/relationships"
    assert client.post(url, json=relationship(nodes, first, second)).status_code == 201
    if reverse:
        first, second = second, first
    assert client.post(url, json=relationship(nodes, first, second)).status_code == 409


@pytest.mark.parametrize("kind", ["PREREQUISITE_OF", "PART_OF"])
def test_cycle_rejection_rolls_back_edge_update(client, login, kind):
    login()
    nodes = graph_nodes(client)
    url = BASE + "/relationships"
    for source, target in [("normalisation", "sql-join"), ("sql-join", "database-transactions")]:
        assert client.post(url, json=relationship(nodes, source, target, kind)).status_code == 201
    closing = relationship(nodes, "database-transactions", "normalisation", kind)
    assert client.post(url, json=closing).status_code == 409
    harmless = client.post(url, json={**closing, "relation_type": "RELATED_TO"}).json()
    assert client.put(url + f"/{harmless['id']}", json=closing).status_code == 409
    edges = client.get(BASE + "/graph").json()["edges"]
    assert next(edge for edge in edges if edge["id"] == harmless["id"]) == harmless


def test_invalid_endpoints_and_cross_course_mutations_are_rejected(client, login, db):
    login()
    teacher = db.scalar(select(User).where(User.email == "lin@interlearn.example"))
    external = db.scalar(select(Course).where(Course.code == "AIP202TC"))
    db.get(CourseMembership, (teacher.id, external.id)).role = "TEACHER"
    db.commit()
    nodes = graph_nodes(client)
    url = BASE + "/relationships"
    cross = relationship(nodes, "sql-join", "data-preprocessing", "PART_OF")
    assert client.post(url, json=cross).status_code == 403
    assert client.post(url, json={**cross, "target_topic_id": 2_000_000_000}).status_code == 404
    assert client.post(url, json={**cross, "target_topic_id": cross["source_topic_id"]}).status_code == 422
    sample = next(edge for edge in client.get(BASE + "/graph").json()["edges"] if edge["is_example"])
    assert client.put(url + f"/{sample['id']}", json=cross).status_code == 403
    assert client.delete(url + f"/{sample['id']}").status_code == 403


def test_prerequisites_return_independent_paths_up_to_requested_depth(client, db):
    nodes = graph_nodes(client)
    # Additional links model a graph that already has sanctioned cross-course edges.
    for source, target in [
        ("data-preprocessing", "sql-join"),
        ("entity-relationship-model", "sql-join"),
        ("normalisation", "sql-join"),
        ("data-preprocessing", "entity-relationship-model"),
    ]:
        db.add(TopicRelationship(**relationship(nodes, source, target, "PREREQUISITE_OF")))
    db.commit()
    url = BASE + "/topics/sql-join/prerequisites"
    paths = client.get(url).json()
    assert sorted(row["depth"] for row in paths) == [1, 1, 1, 2, 2, 3]
    cross_paths = [row for row in paths if row["course_code"] == "AIP202TC"]
    assert [row["depth"] for row in cross_paths] == [1, 2, 3]
    assert cross_paths[-1]["topic_path"] == [nodes[slug] for slug in [
        "data-preprocessing", "entity-relationship-model", "normalisation", "sql-join",
    ]]
    assert all(len(row["relationship_path"]) == row["depth"] for row in paths)
    assert len(client.get(url, params={"max_depth": 1}).json()) == 3
    assert client.get(url, params={"max_depth": 13}).status_code == 422
    assert client.get(BASE + "/topics/database-transactions/prerequisites").json() == []
