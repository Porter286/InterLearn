from typing import Annotated

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import and_, func, select, text
from sqlalchemy.exc import OperationalError

from app.auth import DbSession, router as auth_router
from app.discussions import router as discussion_router
from app.governance import router as governance_router
from app.insights import router as insights_router
from app.knowledge import router as knowledge_router
from app.knowledge_queries import list_topics, require_course, require_topic
from app.models import MAX_TEACHING_WEEK, MIN_TEACHING_WEEK, Course, CourseTopic
from app.provenance import router as provenance_router
from app.resources import PDF_LIMIT, router as resource_router
from app.schemas import CourseDetail, CourseSummary, TopicDetail, TopicSummary

app = FastAPI(title="InterLearn API", version="0.3.0")
api = APIRouter(prefix="/api")


@app.middleware("http")
async def reject_oversized_pdf_request(request: Request, call_next):
    if request.method == "POST" and request.url.path.rstrip("/").endswith("/pdf"):
        length = request.headers.get("content-length")
        if length and length.isdecimal() and int(length) > PDF_LIMIT + 64 * 1024:
            return JSONResponse({"detail": "PDF uploads are limited to 10 MiB."}, status_code=413)
    return await call_next(request)

TOPIC_CONNECTIONS = text("""
    SELECT
        relationship.relation_type,
        CASE
            WHEN relationship.relation_type = 'RELATED_TO' THEN 'undirected'
            WHEN relationship.source_topic_id = :topic_id THEN 'outgoing'
            ELSE 'incoming'
        END AS direction,
        course.code AS course_code,
        other_topic.slug AS topic_slug,
        other_topic.title AS topic_title,
        relationship.explanation
    FROM topic_relationships AS relationship
    JOIN course_topics AS other_topic ON other_topic.id = CASE
        WHEN relationship.source_topic_id = :topic_id THEN relationship.target_topic_id
        ELSE relationship.source_topic_id
    END
    JOIN courses AS course ON course.id = other_topic.course_id
    WHERE :topic_id IN (relationship.source_topic_id, relationship.target_topic_id)
    ORDER BY course.code, other_topic.title, relationship.relation_type, direction
""")


@api.get("/health")
def health(db: DbSession):
    try:
        db.scalar(select(1))
    except OperationalError as error:
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return {"status": "ok", "database": db.get_bind().dialect.name}


@api.get("/courses", response_model=list[CourseSummary])
def courses(db: DbSession):
    statement = (
        select(Course.code, Course.title, Course.description, func.count(CourseTopic.id).label("topic_count"))
        .outerjoin(CourseTopic, and_(CourseTopic.course_id == Course.id, CourseTopic.deleted_at.is_(None)))
        .group_by(Course.id)
        .order_by(Course.code)
    )
    return db.execute(statement).mappings().all()


@api.get("/courses/{course_code}", response_model=CourseDetail)
def course_detail(course_code: str, db: DbSession):
    course = require_course(db, course_code)
    topics = list_topics(db, course)
    return {
        "code": course.code, "title": course.title, "description": course.description,
        "topic_count": len(topics), "topics": topics,
    }


@api.get("/courses/{course_code}/topics", response_model=list[TopicSummary])
def course_topics(
    course_code: str,
    db: DbSession,
    week: Annotated[int | None, Query(ge=MIN_TEACHING_WEEK, le=MAX_TEACHING_WEEK)] = None,
):
    return list_topics(db, require_course(db, course_code), week)


@api.get("/courses/{course_code}/topics/{topic_slug}", response_model=TopicDetail)
def topic_detail(course_code: str, topic_slug: str, db: DbSession):
    course = require_course(db, course_code)
    topic = require_topic(db, course, topic_slug)
    connections = db.execute(TOPIC_CONNECTIONS, {"topic_id": topic.id}).mappings().all()
    return {
        **TopicSummary.model_validate(topic).model_dump(),
        "course_code": course.code,
        "description": topic.description,
        "connections": connections,
    }


api.include_router(auth_router)
api.include_router(knowledge_router)
api.include_router(governance_router)
api.include_router(resource_router)
api.include_router(discussion_router)
api.include_router(insights_router)
api.include_router(provenance_router)
app.include_router(api)
