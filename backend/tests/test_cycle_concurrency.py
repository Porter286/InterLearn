from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def test_cycle_rejects_the_entire_multi_edge_statement(db):
    before = db.scalar(text("SELECT count(*) FROM topic_relationships"))
    first, second = db.execute(text("""
        SELECT id FROM course_topics WHERE slug IN ('sql-join', 'database-transactions')
        ORDER BY id
    """)).scalars().all()
    with pytest.raises(DBAPIError) as error:
        with db.begin_nested():
            db.execute(text("""
                INSERT INTO topic_relationships (source_topic_id, target_topic_id, relation_type, explanation)
                VALUES (:first, :second, 'PART_OF', 'First direction'),
                       (:second, :first, 'PART_OF', 'Reverse direction')
            """), {"first": first, "second": second})
    assert error.value.orig.diag.constraint_name == "ck_topic_relationships_acyclic"
    assert db.scalar(text("SELECT count(*) FROM topic_relationships")) == before


@pytest.mark.parametrize(("isolation", "loser_state"), [
    ("READ COMMITTED", "23514"), ("REPEATABLE READ", "40001"),
])
def test_concurrent_opposite_prerequisites_cannot_both_commit(isolated_database, isolation, loser_state):
    connection, _ = isolated_database
    with connection.begin():
        schema = connection.scalar(text("SELECT current_schema()"))
        quoted_schema = connection.dialect.identifier_preparer.quote(schema)
        course = connection.scalar(text("""
            INSERT INTO courses (code, title, description)
            VALUES (:code, 'Concurrency test', '') RETURNING id
        """), {"code": "TEST-" + uuid4().hex[:10].upper()})
        topics = connection.execute(text("""
            INSERT INTO course_topics (course_id, slug, title, definition, description, position)
            VALUES (:course, 'first', 'First', '', '', 1), (:course, 'second', 'Second', '', '', 2)
            RETURNING id
        """), {"course": course}).scalars().all()

    barrier = Barrier(2, timeout=10)

    def create_edge(source, target):
        try:
            with connection.engine.connect().execution_options(isolation_level=isolation) as worker:
                with worker.begin():
                    worker.execute(text(f"SET LOCAL search_path TO {quoted_schema}"))
                    worker.execute(text("SET LOCAL statement_timeout TO '10s'"))
                    worker.execute(text("SELECT id FROM course_topics WHERE id = :id"), {"id": source})
                    barrier.wait()
                    worker.execute(text("""
                        INSERT INTO topic_relationships (source_topic_id, target_topic_id, relation_type, explanation)
                        VALUES (:source, :target, 'PREREQUISITE_OF', 'Concurrent test')
                    """), {"source": source, "target": target})
            return "committed"
        except DBAPIError as error:
            return error.orig.sqlstate

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(create_edge, *topics)
        second = executor.submit(create_edge, *reversed(topics))
        assert {first.result(timeout=15), second.result(timeout=15)} == {"committed", loser_state}
    with connection.begin():
        assert connection.scalar(text("""
            SELECT count(*) FROM topic_relationships WHERE source_topic_id IN (:first, :second)
        """), {"first": topics[0], "second": topics[1]}) == 1
