from fastapi import APIRouter
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import Actor, DbSession, require_member, require_teacher
from app.collaboration_models import AuditEvent
from app.knowledge_queries import require_course, require_topic
from app.models import User

router = APIRouter(prefix="/courses", tags=["provenance"])


def audit(db: Session, course_id: int, actor_id: int | None, action: str,
          entity_type: str, entity_id: int, **details) -> None:
    db.add(AuditEvent(course_id=course_id, actor_id=actor_id, action=action,
                      entity_type=entity_type, entity_id=entity_id, details=details))


def topic_actor(db: Session, actor_id: int, proposal_id: int | None = None) -> None:
    db.execute(text("""
        SELECT set_config('interlearn.actor_id', :actor, true),
               set_config('interlearn.proposal_id', :proposal, true)
    """), {"actor": str(actor_id), "proposal": str(proposal_id) if proposal_id else ""})


TOPIC_HISTORY = text("""
    SELECT version.version, version.title, version.definition, version.description,
           version.position, version.created_at, version.proposal_id,
           editor.display_name AS editor
    FROM topic_versions AS version
    LEFT JOIN users AS editor ON editor.id = version.editor_id
    WHERE version.topic_id = :topic_id
    ORDER BY version.version DESC
""")


@router.get("/{code}/topics/{slug}/history")
def topic_history(code: str, slug: str, actor: Actor, db: DbSession):
    course = require_course(db, code)
    require_member(db, actor, course)
    topic = require_topic(db, course, slug)
    return [dict(row) for row in db.execute(TOPIC_HISTORY, {"topic_id": topic.id}).mappings()]


@router.get("/{code}/audit")
def course_audit(code: str, actor: Actor, db: DbSession):
    course = require_course(db, code)
    require_teacher(db, actor, course)
    result = db.execute(select(
        AuditEvent.id, AuditEvent.action, AuditEvent.entity_type, AuditEvent.entity_id,
        AuditEvent.details, AuditEvent.created_at, User.display_name.label("actor"),
    ).outerjoin(User, User.id == AuditEvent.actor_id).where(
        AuditEvent.course_id == course.id,
    ).order_by(AuditEvent.id.desc()).limit(100))
    return [dict(row) for row in result.mappings()]
