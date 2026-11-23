from sqlalchemy import select

from app.models import Course, CourseTopic


def test_health_and_course_catalogue(client):
    assert client.get("/api/health").json() == {"status": "ok", "database": "postgresql"}
    response = client.get("/api/courses")
    assert response.status_code == 200
    assert [(row["code"], row["topic_count"]) for row in response.json()] == [
        ("AIP202TC", 4), ("SOE206TC", 4),
    ]


def test_course_detail_and_ordered_topics(client):
    response = client.get("/api/courses/SOE206TC")
    assert response.status_code == 200
    detail = response.json()
    topics = client.get("/api/courses/SOE206TC/topics")
    assert topics.status_code == 200
    assert detail["topic_count"] == len(detail["topics"]) == 4
    assert detail["topics"] == topics.json()
    assert [item["slug"] for item in topics.json()] == [
        "entity-relationship-model", "normalisation", "sql-join", "database-transactions",
    ]


def test_catalogue_includes_courses_without_topics(client, db):
    db.add(Course(code="EMPTY101", title="New course", description="A new example course."))
    db.commit()
    catalogue = client.get("/api/courses").json()
    assert next(course for course in catalogue if course["code"] == "EMPTY101")["topic_count"] == 0
    assert client.get("/api/courses/EMPTY101/topics").json() == []


def test_topic_reads_postgresql_changes_and_cross_course_links(client, db):
    topic = db.scalars(select(CourseTopic).where(CourseTopic.slug == "sql-join")).one()
    topic.definition = "A definition updated in PostgreSQL."
    db.commit()

    response = client.get("/api/courses/SOE206TC/topics/sql-join")
    assert response.status_code == 200
    assert response.json()["definition"] == topic.definition
    assert response.json()["connections"] == [{
        "relation_type": "RELATED_TO",
        "direction": "undirected",
        "course_code": "AIP202TC",
        "topic_slug": "data-preprocessing",
        "topic_title": "Data Preprocessing",
        "explanation": "SQL joins assemble source tables and labels into a training dataset.",
    }]
    reverse = client.get("/api/courses/AIP202TC/topics/data-preprocessing").json()
    assert any(link["course_code"] == "SOE206TC" and link["topic_slug"] == "sql-join"
               for link in reverse["connections"])


def test_prerequisite_direction(client):
    path = "/api/courses/SOE206TC/topics/"
    original = client.get(path + "entity-relationship-model").json()["connections"][0]
    reverse = client.get(path + "normalisation").json()["connections"][0]
    assert (original["direction"], original["topic_slug"]) == ("outgoing", "normalisation")
    assert (reverse["direction"], reverse["topic_slug"]) == ("incoming", "entity-relationship-model")
    assert original["relation_type"] == reverse["relation_type"] == "PREREQUISITE_OF"


def test_unknown_course_and_topic_outside_course_return_404(client):
    assert client.get("/api/courses/UNKNOWN").status_code == 404
    assert client.get("/api/courses/UNKNOWN/topics").status_code == 404
    response = client.get("/api/courses/AIP202TC/topics/sql-join")
    assert response.status_code == 404
    assert response.json()["detail"] == "Topic not found"
