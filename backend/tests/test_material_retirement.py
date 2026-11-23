import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.seed import seed_demo

COURSE = "/api/courses/SOE206TC"
IMPORTS = COURSE + "/material-imports"
LEGACY_TABLES = {
    "material_imports", "material_topic_candidates", "material_relation_candidates", "topic_source_references",
}


def test_retired_material_routes_and_topic_sources_are_gone(client, account):
    account("lin")
    initial = client.get(f"{COURSE}/topics").json()
    for path in (IMPORTS, f"{IMPORTS}/direct", f"{IMPORTS}/1/topics", f"{IMPORTS}/1/relations",
                 f"{IMPORTS}/1/publish"):
        assert client.post(path).status_code == 404
    assert client.put(f"{IMPORTS}/1/topics/1").status_code == 404
    for path in (f"{IMPORTS}/1/sections/1", f"{IMPORTS}/1/file"):
        assert client.get(path).status_code == 404
    assert not any(IMPORTS in path or "/material-imports" in path
                   for path in client.get("/openapi.json").json()["paths"])
    assert client.get(f"{COURSE}/topics").json() == initial
    topic = client.get(f"{COURSE}/topics/sql-join")
    assert topic.status_code == 200
    assert topic.json()["title"] == "SQL JOIN"
    assert "sources" not in topic.json()


def add_resource(connection, title, sha_byte):
    return connection.execute(text("""
        WITH resource AS (
            INSERT INTO learning_resources (course_id, creator_id, title, kind)
            SELECT c.id, u.id, :title, 'PDF' FROM courses c, users u
            WHERE c.code = 'SOE206TC' AND u.email = 'lin@interlearn.example'
            RETURNING id, creator_id
        )
        INSERT INTO resource_versions
            (resource_id, version, creator_id, storage_key, media_type, sha256, byte_size, page_count)
        SELECT id, 1, creator_id, repeat(:sha_byte, 32) || '.pdf', 'application/pdf',
               decode(repeat(:sha_byte, 64), 'hex'), 100, 1 FROM resource
        RETURNING resource_id, id AS version_id
    """), {"title": title, "sha_byte": sha_byte}).mappings().one()


def add_legacy_material(connection):
    ids = add_resource(connection, "Archived lecture", "a")
    connection.execute(text("""
        INSERT INTO material_imports
            (course_id, resource_id, version_id, importer_id, digest, filename, material_type, origin,
             locator_type, sections)
        SELECT r.course_id, r.id, v.id, v.creator_id, v.sha256, 'lecture.pdf', 'LECTURE', 'UPLOAD', 'PAGE', '[]'
        FROM learning_resources r, resource_versions v
        WHERE r.id = :resource_id AND v.id = :version_id
    """), ids)
    return ids


def seed_previous_revision(connection, config):
    command.downgrade(config, "0007_topic_removal")
    with Session(connection) as session:
        seed_demo(session)
        session.flush()


def test_material_migration_preserves_formal_versions_and_history(isolated_database):
    connection, config = isolated_database
    with connection.begin():
        seed_previous_revision(connection, config)
        legacy = add_legacy_material(connection)
        formal = add_resource(connection, "Formal PDF", "b")
        connection.execute(text("""
            INSERT INTO audit_events (course_id, action, entity_type, entity_id, details)
            SELECT course_id, 'RESOURCE_CREATED', 'resource', id, '{}'
            FROM learning_resources WHERE id = :resource_id
        """), legacy)
        command.upgrade(config, "head")
        assert LEGACY_TABLES.isdisjoint(inspect(connection).get_table_names())
        assert connection.execute(text("SELECT id FROM learning_resources")).scalars().all() == [formal["resource_id"]]
        assert connection.execute(text("SELECT id FROM resource_versions")).scalars().all() == [formal["version_id"]]
        assert connection.execute(text("SELECT entity_id FROM audit_events")).scalars().all() == [legacy["resource_id"]]
        for statement in ("DELETE FROM resource_versions", "UPDATE audit_events SET details = '{}'"):
            with pytest.raises(IntegrityError, match="append-only"):
                with connection.begin_nested():
                    connection.execute(text(statement))


@pytest.mark.parametrize("dependency", ["recommendation", "proposal", "non-imported version"])
def test_material_migration_aborts_if_resource_is_shared(isolated_database, dependency):
    connection, config = isolated_database
    with connection.begin():
        seed_previous_revision(connection, config)
        legacy = add_legacy_material(connection)
        if dependency == "recommendation":
            statement = """
                INSERT INTO topic_resources (course_id, topic_id, resource_id, recommended_version_id, recommender_id)
                SELECT t.course_id, t.id, v.resource_id, v.id, v.creator_id
                FROM course_topics t, resource_versions v
                WHERE t.slug = 'sql-join' AND v.id = :version_id
            """
        elif dependency == "proposal":
            statement = """
                INSERT INTO knowledge_proposals (origin_course_id, proposer_id, kind, payload, snapshot, rationale)
                SELECT r.course_id, r.creator_id, 'RESOURCE_RECOMMENDATION',
                       jsonb_build_object('resource_id', r.id), '{}', 'Retain referenced resource'
                FROM learning_resources r WHERE r.id = :resource_id
            """
        else:
            statement = """
                INSERT INTO resource_versions (resource_id, version, creator_id, source_url, media_type)
                SELECT resource_id, 2, creator_id, 'https://example.org/version', 'application/pdf'
                FROM resource_versions WHERE id = :version_id
            """
        connection.execute(text(statement), legacy)
        with pytest.raises(DBAPIError, match="formal course content|non-imported version"):
            with connection.begin_nested():
                command.upgrade(config, "head")
        assert LEGACY_TABLES <= set(inspect(connection).get_table_names())
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0007_topic_removal"
        assert connection.execute(text("SELECT count(*) FROM material_imports")).scalar_one() == 1
        assert connection.execute(text("SELECT count(*) FROM learning_resources")).scalar_one() == 1
