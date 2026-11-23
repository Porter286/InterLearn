from fastapi import APIRouter
from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import insert

from app.auth import Actor, DbSession, require_teacher
from app.collaboration_models import ResourceFeedback
from app.collaboration_schemas import FeedbackInput, Id
from app.knowledge import commit_changes
from app.knowledge_queries import require_course
from app.resources import ASSOCIATION_ROUTE, association_for, topic_access

router = APIRouter(prefix="/courses", tags=["feedback and insights"])

DISCUSSION_INSIGHTS = text("""
    WITH question_state AS (
        SELECT question.id, question.topic_id, count(answer.id) AS answers,
               count(verification.answer_id) > 0 AS verified
        FROM questions AS question
        JOIN course_topics AS topic ON topic.id = question.topic_id AND topic.course_id = :course_id
        LEFT JOIN answers AS answer ON answer.question_id = question.id AND answer.deleted_at IS NULL
        LEFT JOIN answer_verifications AS verification
               ON (verification.answer_id, verification.revision) = (answer.id, answer.revision)
        WHERE question.deleted_at IS NULL GROUP BY question.id, question.topic_id
    )
    SELECT topic.slug, topic.title, count(state.id) AS questions,
           count(state.id) FILTER (WHERE state.answers = 0) AS unanswered,
           count(state.id) FILTER (WHERE state.verified) AS verified,
           count(state.id) FILTER (WHERE state.verified)::float / count(state.id) AS verified_coverage
    FROM course_topics AS topic JOIN question_state AS state ON state.topic_id = topic.id
    WHERE topic.course_id = :course_id
    GROUP BY topic.id ORDER BY unanswered DESC, verified_coverage ASC, topic.title
""")

FEEDBACK_INSIGHTS = text("""
    SELECT association.id AS association_id, topic.slug, resource.title,
           count(*) AS ratings, round(avg(feedback.helpfulness), 2)::float AS helpfulness,
           round(avg(feedback.difficulty), 2)::float AS difficulty,
           count(*) FILTER (WHERE feedback.needs_clarification) AS clarification
    FROM resource_feedback AS feedback
    JOIN topic_resources AS association ON association.id = feedback.association_id
    JOIN learning_resources AS resource ON resource.id = association.resource_id
    JOIN course_topics AS topic ON topic.id = association.topic_id
    WHERE association.course_id = :course_id
    GROUP BY association.id, topic.slug, resource.title ORDER BY clarification DESC, difficulty DESC, resource.title
""")

ANCHOR_INSIGHTS = text("""
    SELECT association.id AS association_id, topic.slug, resource.title, anchor.version_id,
           version.version, anchor.kind, anchor.page, anchor.timestamp_ms / 30000 * 30000 AS start_ms,
           CASE WHEN anchor.timestamp_ms IS NOT NULL THEN
               least(CAST(version.duration_ms AS bigint), CAST(anchor.timestamp_ms / 30000 * 30000 AS bigint) + 30000)
           END AS end_ms,
           count(*) AS mentions
    FROM content_anchors AS anchor
    JOIN topic_resources AS association ON association.id = anchor.association_id
    JOIN learning_resources AS resource ON resource.id = association.resource_id
    JOIN course_topics AS topic ON topic.id = association.topic_id
    JOIN resource_versions AS version ON version.id = anchor.version_id
    WHERE association.course_id = :course_id
      AND (EXISTS (SELECT 1 FROM annotations WHERE anchor_id = anchor.id)
           OR EXISTS (SELECT 1 FROM questions WHERE anchor_id = anchor.id AND deleted_at IS NULL))
    GROUP BY association.id, topic.slug, resource.title, anchor.version_id, version.version,
             anchor.kind, anchor.page, start_ms, end_ms
    ORDER BY mentions DESC, resource.title, version.version, anchor.page, start_ms LIMIT 20
""")


@router.get(ASSOCIATION_ROUTE + "/feedback")
def own_feedback(code: str, slug: str, association_id: Id, actor: Actor, db: DbSession):
    _, topic = topic_access(db, actor, code, slug)
    association = association_for(db, topic, association_id)
    feedback = db.get(ResourceFeedback, (association.id, actor.id))
    return FeedbackInput.model_validate(feedback, from_attributes=True) if feedback else None


@router.put(ASSOCIATION_ROUTE + "/feedback")
def put_feedback(code: str, slug: str, association_id: Id, data: FeedbackInput, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        association = association_for(db, topic, association_id)
        fields = data.model_dump()
        db.execute(insert(ResourceFeedback).values(association_id=association.id, user_id=actor.id, **fields)
                   .on_conflict_do_update(index_elements=[ResourceFeedback.association_id, ResourceFeedback.user_id],
                                          set_={**fields, "updated_at": func.now()}))
        return data


@router.get("/{code}/insights")
def course_insights(code: str, actor: Actor, db: DbSession):
    course = require_course(db, code)
    require_teacher(db, actor, course)
    return {name: [dict(row) for row in db.execute(query, {"course_id": course.id}).mappings()]
            for name, query in (("discussion", DISCUSSION_INSIGHTS), ("resources", FEEDBACK_INSIGHTS),
                                ("anchors", ANCHOR_INSIGHTS))}
