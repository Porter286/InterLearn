"""Course-scoped reads and PostgreSQL knowledge traversal."""

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.models import Course, CourseTopic, TopicTeachingWeek


def require_course(db: Session, code: str) -> Course:
    course = db.scalar(select(Course).where(Course.code == code))
    if course is None:
        raise HTTPException(404, "Course not found")
    return course


def require_topic(db: Session, course: Course, slug: str, *, lock: bool = False, reference: bool = False) -> CourseTopic:
    query = select(CourseTopic).where(
        CourseTopic.course_id == course.id, CourseTopic.slug == slug, CourseTopic.deleted_at.is_(None),
    )
    if reference:
        query = query.with_for_update(read=True, key_share=True)
    topic = db.scalar(query.with_for_update() if lock else query)
    if topic is None:
        raise HTTPException(404, "Topic not found")
    return topic


def list_topics(db: Session, course: Course, week: int | None = None) -> list[CourseTopic]:
    statement = select(CourseTopic).where(CourseTopic.course_id == course.id, CourseTopic.deleted_at.is_(None)).options(
        selectinload(CourseTopic.teaching_week_rows)
    )
    if week is None:
        first_week = select(func.min(TopicTeachingWeek.week)).where(
            TopicTeachingWeek.topic_id == CourseTopic.id
        ).scalar_subquery()
        statement = statement.order_by(first_week.nulls_last())
    else:
        statement = statement.where(CourseTopic.teaching_week_rows.any(TopicTeachingWeek.week == week))
    return list(db.scalars(statement.order_by(CourseTopic.position, CourseTopic.slug)))


COURSE_GRAPH = text("""
    WITH course_topics_here AS (
        SELECT id FROM course_topics WHERE course_id = :course_id AND deleted_at IS NULL
    ),
    visible_edges AS (
        SELECT edge.id, edge.source_topic_id, edge.target_topic_id,
               edge.relation_type, edge.explanation, edge.is_example
        FROM topic_relationships AS edge
        WHERE edge.source_topic_id IN (SELECT id FROM course_topics_here)
           OR edge.target_topic_id IN (SELECT id FROM course_topics_here)
    ),
    visible_topics AS (
        SELECT id FROM course_topics_here
        UNION SELECT source_topic_id FROM visible_edges
        UNION SELECT target_topic_id FROM visible_edges
    ),
    nodes AS (
        SELECT topic.id, topic.slug, topic.title, topic.definition, topic.position,
               ARRAY(SELECT week FROM topic_teaching_weeks WHERE topic_id = topic.id ORDER BY week) AS teaching_weeks,
               course.code AS course_code
        FROM visible_topics
        JOIN course_topics AS topic USING (id)
        JOIN courses AS course ON course.id = topic.course_id
    )
    SELECT
        COALESCE((SELECT jsonb_agg(to_jsonb(nodes) ORDER BY course_code, position, slug)
                  FROM nodes), '[]') AS nodes,
        COALESCE((SELECT jsonb_agg(to_jsonb(visible_edges) ORDER BY id)
                  FROM visible_edges), '[]') AS edges
""")


TOPIC_REMOVAL_BLOCKERS = text("""
    SELECT array_remove(ARRAY[
        CASE WHEN EXISTS (
            SELECT 1 FROM topic_relationships WHERE :topic_id IN (source_topic_id, target_topic_id)
        ) THEN 'knowledge relationships' END,
        CASE WHEN EXISTS (
            SELECT 1 FROM topic_resources WHERE topic_id = :topic_id
        ) THEN 'recommended resources' END,
        CASE WHEN EXISTS (
            SELECT 1 FROM questions WHERE topic_id = :topic_id AND deleted_at IS NULL
        ) THEN 'questions' END,
        CASE WHEN EXISTS (
            SELECT 1 FROM knowledge_proposals
            WHERE status IN ('PENDING', 'PARTIALLY_APPROVED')
              AND (snapshot -> 'topics') ? CAST(:topic_id AS text)
        ) THEN 'pending contributions' END
    ], NULL)
""")


RECURSIVE_PREREQUISITES = text("""
    WITH RECURSIVE prerequisites(topic_id, depth, topic_path, relationship_path) AS (
        SELECT edge.source_topic_id, 1,
               ARRAY[edge.source_topic_id, edge.target_topic_id], ARRAY[edge.id]
        FROM topic_relationships AS edge
        WHERE edge.target_topic_id = :topic_id AND edge.relation_type = 'PREREQUISITE_OF'
        UNION ALL
        SELECT edge.source_topic_id, previous.depth + 1,
               array_prepend(edge.source_topic_id, previous.topic_path),
               array_prepend(edge.id, previous.relationship_path)
        FROM prerequisites AS previous
        JOIN topic_relationships AS edge ON edge.target_topic_id = previous.topic_id
        WHERE edge.relation_type = 'PREREQUISITE_OF'
          AND previous.depth < :max_depth
          AND NOT (edge.source_topic_id = ANY(previous.topic_path))
    )
    SELECT path.topic_id, topic.title, course.code AS course_code,
           topic.slug AS topic_slug, path.depth, path.topic_path, path.relationship_path
    FROM prerequisites AS path
    JOIN course_topics AS topic ON topic.id = path.topic_id
    JOIN courses AS course ON course.id = topic.course_id
    ORDER BY path.depth, course.code, topic.title, path.relationship_path
""")
