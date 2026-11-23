from alembic import command
from pypdf import PdfWriter
from sqlalchemy import text

from io import BytesIO

BASE = "/api/courses/SOE206TC"
TOPIC = BASE + "/topics/sql-join"


def test_teaching_weeks_sort_and_filter_the_course(client, account):
    account("lin")
    original = client.get(BASE).json()["topics"]
    assert all(topic["teaching_weeks"] == [] for topic in original)

    def assign(slug, weeks):
        path = f"{BASE}/topics/{slug}"
        topic = client.get(path).json()
        fields = {key: topic[key] for key in ("title", "definition", "description", "position")}
        response = client.put(path, json={**fields, "teaching_weeks": weeks})
        assert response.status_code == 200, response.text
        return response.json()

    assert assign("entity-relationship-model", [2])["teaching_weeks"] == [2]
    assert assign("normalisation", [2, 1, 2])["teaching_weeks"] == [1, 2]
    assert assign("sql-join", [1, 3])["teaching_weeks"] == [1, 3]
    assert [topic["slug"] for topic in client.get(BASE).json()["topics"]] == [
        "normalisation", "sql-join", "entity-relationship-model", "database-transactions",
    ]
    assert [topic["slug"] for topic in client.get(BASE + "/topics", params={"week": 2}).json()] == [
        "entity-relationship-model", "normalisation",
    ]
    assert client.get(BASE + "/topics", params={"week": 4}).json() == []
    assert client.get(BASE + "/topics", params={"week": -1}).status_code == 422
    assert next(node for node in client.get(BASE + "/graph").json()["nodes"]
                if node["slug"] == "sql-join")["teaching_weeks"] == [1, 3]


def test_week_zero_is_assignable_filterable_and_distinct_from_unassigned(client, account):
    account("lin")
    for slug, weeks in (("normalisation", [1]), ("sql-join", [53, 0])):
        path = f"{BASE}/topics/{slug}"
        topic = client.get(path).json()
        fields = {key: topic[key] for key in ("title", "definition", "description", "position")}
        response = client.put(path, json={**fields, "teaching_weeks": weeks})
        assert response.status_code == 200, response.text
        assert response.json()["teaching_weeks"] == sorted(weeks)

    ordered = client.get(BASE).json()["topics"]
    assert [topic["slug"] for topic in ordered[:2]] == ["sql-join", "normalisation"]
    assert all(topic["teaching_weeks"] == [] for topic in ordered[2:])
    filtered = client.get(BASE + "/topics", params={"week": 0})
    assert filtered.status_code == 200
    assert [topic["slug"] for topic in filtered.json()] == ["sql-join"]


def test_teaching_week_writes_use_existing_teacher_permissions(client, account):
    fields = {"slug": "joins-review", "title": "Joins review", "definition": "Review join matching.",
              "description": "Practise interpreting query results.", "position": 6}
    assert client.post(BASE + "/topics", json={**fields, "teaching_weeks": [1]}).status_code == 401
    account("maya")
    assert client.post(BASE + "/topics", json={**fields, "teaching_weeks": [1]}).status_code == 403
    account("chen")
    assert client.post(BASE + "/topics", json={**fields, "teaching_weeks": [1]}).status_code == 403
    account("lin")
    assert client.post(BASE + "/topics", json={**fields, "teaching_weeks": [-1]}).status_code == 422
    assert client.post(BASE + "/topics", json={**fields, "teaching_weeks": [54]}).status_code == 422
    created = client.post(BASE + "/topics", json={**fields, "teaching_weeks": [3, 1]})
    assert created.status_code == 201
    assert created.json()["teaching_weeks"] == [1, 3]
    slug = fields.pop("slug")
    path = BASE + "/topics/" + slug
    assert client.put(path, json=fields).json()["teaching_weeks"] == [1, 3]
    assert client.put(path, json={**fields, "teaching_weeks": []}).json()["teaching_weeks"] == []
    assert client.get(path).json()["teaching_weeks"] == []


def test_week_migration_preserves_existing_topic_and_history(isolated_database):
    connection, config = isolated_database
    with connection.begin():
        command.downgrade(config, "0003_collaborative_learning")
        course = connection.scalar(text(
            "INSERT INTO courses (code, title, description) VALUES ('TEST101', 'Existing course', 'Course text') RETURNING id"
        ))
        topic = connection.execute(text("""
            INSERT INTO course_topics (course_id, slug, title, definition, description, position)
            VALUES (:course, 'existing', 'Existing topic', 'Definition', 'Original body', 5)
            RETURNING id, course_id, title, definition, description, position, revision
        """), {"course": course}).one()
        command.upgrade(config, "head")
        assert connection.execute(text("""
            SELECT id, course_id, title, definition, description, position, revision FROM course_topics WHERE id = :id
        """), {"id": topic.id}).one() == topic
        assert connection.scalar(text("SELECT count(*) FROM topic_teaching_weeks")) == 0
        assert connection.scalar(text("SELECT description FROM topic_versions WHERE topic_id = :id"),
                                 {"id": topic.id}) == "Original body"


def test_recommendation_rationale_may_be_omitted_null_or_blank(client, account, monkeypatch, tmp_path):
    account("lin")
    for index, rationale in enumerate(({}, {"rationale": None}, {"rationale": " \t "}, {"rationale": "Keep this."})):
        response = client.post(TOPIC + "/resources", json={
            "external": {"title": f"Example {index}", "source_url": "https://example.org", "kind": "WEBSITE"},
            **rationale,
        })
        assert response.status_code == 201, response.text
        assert response.json()["rationale"] == ("Keep this." if index == 3 else None)

    monkeypatch.setenv("INTERLEARN_FILE_STORAGE", str(tmp_path))
    pdf = PdfWriter()
    pdf.add_blank_page(width=600, height=800)
    stream = BytesIO()
    pdf.write(stream)
    uploaded = client.post(TOPIC + "/resources/pdf", data={"title": "Optional rationale PDF"},
                           files={"file": ("fixture.pdf", stream.getvalue(), "application/pdf")})
    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["rationale"] is None
    assert uploaded.json()["recommended_version"]["is_hosted"]
