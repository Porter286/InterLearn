from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.auth import Actor, DbSession, require_teacher
from app.knowledge_queries import COURSE_GRAPH, RECURSIVE_PREREQUISITES, TOPIC_REMOVAL_BLOCKERS, require_course, require_topic
from app.models import Course, CourseTopic, RelationshipType, TopicRelationship, TopicTeachingWeek
from app.provenance import audit, topic_actor
from app.schemas import CourseGraph, GraphEdge, Prerequisite, RelationshipWrite, TopicCreateWithWeeks, TopicEdit, TopicRecord

router = APIRouter(prefix="/courses", tags=["knowledge"])


@router.get("/{course_code}/graph", response_model=CourseGraph)
def course_graph(course_code: str, db: DbSession):
    course = require_course(db, course_code)
    graph = db.execute(COURSE_GRAPH, {"course_id": course.id}).mappings().one()
    return {"course": course, **graph}


@router.get("/{course_code}/topics/{topic_slug}/prerequisites", response_model=list[Prerequisite])
def prerequisites(
    course_code: str, topic_slug: str, db: DbSession,
    max_depth: Annotated[int, Query(ge=1, le=12)] = 6,
):
    topic = require_topic(db, require_course(db, course_code), topic_slug)
    return db.execute(RECURSIVE_PREREQUISITES, {
        "topic_id": topic.id, "max_depth": max_depth,
    }).mappings().all()


@contextmanager
def commit_changes(db: Session) -> Iterator[None]:
    try:
        yield
        db.commit()
    except DBAPIError as error:
        db.rollback()
        sqlstate = getattr(error.orig, "sqlstate", None)
        constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        if sqlstate in {"40001", "40P01"}:
            raise HTTPException(409, "Concurrent change. Reload and try again.") from error
        messages = {
            "uq_course_topics_course_slug": (409, "A topic with this slug already exists in the course."),
            "uq_course_topics_normalized_title": (409, "A topic with this title already exists in the course."),
            "uq_topic_relationships_endpoints_type": (409, "This relationship already exists."),
            "ck_topic_relationships_acyclic": (409, "This relationship would create a cycle."),
            "ck_topic_relationships_distinct": (422, "A topic cannot be related to itself."),
            "uq_topic_resources_pair": (409, "This resource is already recommended for this topic."),
        }
        if constraint in messages:
            raise HTTPException(*messages[constraint]) from error
        if sqlstate == "23503":
            raise HTTPException(409, "A referenced record changed. Reload and try again.") from error
        raise
    except Exception:
        db.rollback()
        raise


def topic_record(db: Session, course: Course, topic: CourseTopic) -> TopicRecord:
    db.flush()
    return TopicRecord(
        id=topic.id, course_code=course.code, slug=topic.slug, title=topic.title,
        definition=topic.definition, description=topic.description, position=topic.position,
        teaching_weeks=topic.teaching_weeks,
    )


def assign_teaching_weeks(topic: CourseTopic, weeks: list[int]) -> None:
    existing = {row.week: row for row in topic.teaching_week_rows}
    topic.teaching_week_rows = [existing.get(week) or TopicTeachingWeek(week=week) for week in weeks]


@router.post("/{course_code}/topics", response_model=TopicRecord, status_code=201)
def create_topic(course_code: str, data: TopicCreateWithWeeks, db: DbSession, actor: Actor):
    with commit_changes(db):
        course = require_course(db, course_code)
        require_teacher(db, actor, course)
        topic_actor(db, actor.id)
        topic = CourseTopic(course_id=course.id, **data.model_dump(exclude={"teaching_weeks"}))
        assign_teaching_weeks(topic, data.teaching_weeks or [])
        db.add(topic)
        return topic_record(db, course, topic)


@router.put("/{course_code}/topics/{topic_slug}", response_model=TopicRecord)
def update_topic(course_code: str, topic_slug: str, data: TopicEdit, db: DbSession, actor: Actor):
    with commit_changes(db):
        course = require_course(db, course_code)
        require_teacher(db, actor, course)
        topic = require_topic(db, course, topic_slug, lock=True)
        topic_actor(db, actor.id)
        for field, value in data.model_dump(exclude={"teaching_weeks"}).items():
            setattr(topic, field, value)
        if data.teaching_weeks is not None:
            assign_teaching_weeks(topic, data.teaching_weeks)
        return topic_record(db, course, topic)


@router.delete("/{course_code}/topics/{topic_slug}", status_code=204)
def delete_topic(course_code: str, topic_slug: str, db: DbSession, actor: Actor):
    with commit_changes(db):
        course = require_course(db, course_code)
        require_teacher(db, actor, course)
        topic = require_topic(db, course, topic_slug, lock=True)
        blockers = db.scalar(TOPIC_REMOVAL_BLOCKERS, {"topic_id": topic.id})
        if blockers:
            raise HTTPException(409, f"Cannot remove this topic while it has {', '.join(blockers)}.")
        audit(db, course.id, actor.id, "TOPIC_REMOVED", "topic", topic.id,
              before=topic_record(db, course, topic).model_dump(mode="json"))
        topic.deleted_at = datetime.now(timezone.utc)
    return Response(status_code=204)


def require_local_endpoints(db: Session, course: Course, source: int, target: int) -> None:
    endpoints = dict(db.execute(
        select(CourseTopic.id, CourseTopic.course_id)
        .where(CourseTopic.id.in_((source, target)), CourseTopic.deleted_at.is_(None))
        .order_by(CourseTopic.id).with_for_update(read=True, key_share=True)
    ).all())
    if source not in endpoints or target not in endpoints:
        raise HTTPException(404, "Relationship endpoint not found.")
    if endpoints[source] != endpoints[target]:
        raise HTTPException(403, "Cross-course relationships require approval from both courses.")
    if endpoints[source] != course.id:
        raise HTTPException(404, "Relationship does not belong to this course.")


def require_editable_edge(db: Session, course: Course, relationship_id: int) -> TopicRelationship:
    edge = db.get(TopicRelationship, relationship_id, with_for_update=True)
    if edge is None:
        raise HTTPException(404, "Relationship not found.")
    require_local_endpoints(db, course, edge.source_topic_id, edge.target_topic_id)
    if edge.is_example:
        raise HTTPException(403, "This preloaded relationship is read-only.")
    return edge


def apply_edge(db: Session, course: Course, edge: TopicRelationship, data: RelationshipWrite) -> GraphEdge:
    require_local_endpoints(db, course, data.source_topic_id, data.target_topic_id)
    return store_edge(db, edge, data)


def store_edge(db: Session, edge: TopicRelationship, data: RelationshipWrite) -> GraphEdge:
    source, target = data.source_topic_id, data.target_topic_id
    if source == target:
        raise HTTPException(422, "A topic cannot be related to itself.")
    if data.relation_type == RelationshipType.RELATED_TO:
        source, target = sorted((source, target))
    edge.source_topic_id = source
    edge.target_topic_id = target
    edge.relation_type = data.relation_type
    edge.explanation = data.explanation
    db.add(edge)
    db.flush()
    return GraphEdge.model_validate(edge)


@router.post("/{course_code}/relationships", response_model=GraphEdge, status_code=201)
def create_relationship(course_code: str, data: RelationshipWrite, db: DbSession, actor: Actor):
    with commit_changes(db):
        course = require_course(db, course_code)
        require_teacher(db, actor, course)
        created = apply_edge(db, course, TopicRelationship(), data)
        audit(db, course.id, actor.id, "RELATIONSHIP_CREATED", "relationship", created.id,
              after=created.model_dump(mode="json"))
        return created


RelationshipId = Annotated[int, Path(ge=1, le=2_147_483_647)]


@router.put("/{course_code}/relationships/{relationship_id}", response_model=GraphEdge)
def update_relationship(course_code: str, relationship_id: RelationshipId, data: RelationshipWrite,
                        db: DbSession, actor: Actor):
    with commit_changes(db):
        course = require_course(db, course_code)
        require_teacher(db, actor, course)
        edge = require_editable_edge(db, course, relationship_id)
        before = GraphEdge.model_validate(edge).model_dump(mode="json")
        result = apply_edge(db, course, edge, data)
        audit(db, course.id, actor.id, "RELATIONSHIP_UPDATED", "relationship", result.id,
              before=before, after=result.model_dump(mode="json"))
        return result


@router.delete("/{course_code}/relationships/{relationship_id}", status_code=204)
def delete_relationship(course_code: str, relationship_id: RelationshipId, db: DbSession, actor: Actor):
    with commit_changes(db):
        course = require_course(db, course_code)
        require_teacher(db, actor, course)
        edge = require_editable_edge(db, course, relationship_id)
        audit(db, course.id, actor.id, "RELATIONSHIP_REMOVED", "relationship", edge.id,
              before=GraphEdge.model_validate(edge).model_dump(mode="json"))
        db.delete(edge)
    return Response(status_code=204)
