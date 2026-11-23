from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Identity, Index,
    LargeBinary, String, Text, UniqueConstraint, false, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class CreatedAt:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KnowledgeProposal(CreatedAt, Base):
    __tablename__ = "knowledge_proposals"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    origin_course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    proposer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), server_default="PENDING")
    payload: Mapped[dict] = mapped_column(JSONB)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    rationale: Mapped[str] = mapped_column(Text)
    outcome: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    outcome_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("kind IN ('CREATE_TOPIC','UPDATE_TOPIC','CREATE_RELATIONSHIP','UPDATE_RELATIONSHIP','RESOURCE_RECOMMENDATION')", name="ck_proposals_kind"),
        CheckConstraint("status IN ('PENDING','PARTIALLY_APPROVED','APPROVED','REJECTED','STALE')", name="ck_proposals_status"),
        CheckConstraint("jsonb_typeof(payload) = 'object' AND jsonb_typeof(snapshot) = 'object'", name="ck_proposals_payload"),
        CheckConstraint("(status = 'APPROVED') = (outcome IS NOT NULL)", name="ck_proposals_outcome"),
        Index("ix_proposals_proposer", "proposer_id", "id"),
    )


class ProposalScope(Base):
    __tablename__ = "proposal_scopes"
    proposal_id: Mapped[int] = mapped_column(ForeignKey("knowledge_proposals.id"), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)
    __table_args__ = (Index("ix_proposal_scopes_course", "course_id", "proposal_id"),)


class ProposalReview(CreatedAt, Base):
    __tablename__ = "proposal_reviews"
    proposal_id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(primary_key=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(12))
    comment: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(["proposal_id", "course_id"], ["proposal_scopes.proposal_id", "proposal_scopes.course_id"]),
        CheckConstraint("decision IN ('APPROVED','REJECTED')", name="ck_proposal_reviews_decision"),
    )


class TopicVersion(CreatedAt, Base):
    __tablename__ = "topic_versions"
    topic_id: Mapped[int] = mapped_column(ForeignKey("course_topics.id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    definition: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    position: Mapped[int]
    editor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    proposal_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_proposals.id"))


class AuditEvent(CreatedAt, Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(48))
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int]
    details: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (Index("ix_audit_course_id", "course_id", "id"),)


class LearningResource(CreatedAt, Base):
    __tablename__ = "learning_resources"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(180))
    kind: Mapped[str] = mapped_column(String(20))
    __table_args__ = (
        UniqueConstraint("id", "course_id", name="uq_resources_id_course"),
        CheckConstraint("kind IN ('PDF','VIDEO','CODE','WEBSITE','OTHER')", name="ck_resources_kind"),
        Index("ix_resources_course", "course_id"),
    )


class ResourceVersion(CreatedAt, Base):
    __tablename__ = "resource_versions"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("learning_resources.id"))
    version: Mapped[int]
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    source_url: Mapped[str | None] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    media_type: Mapped[str] = mapped_column(String(100))
    sha256: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    byte_size: Mapped[int | None]
    page_count: Mapped[int | None]
    duration_ms: Mapped[int | None]
    __table_args__ = (
        UniqueConstraint("resource_id", "version", name="uq_resource_version_number"),
        UniqueConstraint("id", "resource_id", name="uq_resource_versions_id_resource"),
        CheckConstraint("version > 0 AND (duration_ms IS NULL OR duration_ms >= 0)", name="ck_resource_versions_numbers"),
        CheckConstraint("""
            (source_url IS NOT NULL AND storage_key IS NULL AND sha256 IS NULL AND byte_size IS NULL AND page_count IS NULL)
            OR (source_url IS NULL AND storage_key IS NOT NULL
                AND sha256 IS NOT NULL AND octet_length(sha256) = 32
                AND byte_size IS NOT NULL AND byte_size > 0
                AND storage_key ~ '^[0-9a-f]{32}[.]pdf$' AND page_count IS NOT NULL
                AND page_count > 0 AND media_type = 'application/pdf')
        """, name="ck_resource_versions_source"),
    )


class TopicResource(CreatedAt, Base):
    __tablename__ = "topic_resources"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    topic_id: Mapped[int]
    resource_id: Mapped[int]
    recommended_version_id: Mapped[int]
    recommender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    proposal_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_proposals.id"))
    rationale: Mapped[str | None] = mapped_column(Text)
    learning_order: Mapped[int] = mapped_column(server_default=text("1"))
    difficulty: Mapped[int | None]
    __table_args__ = (
        UniqueConstraint("topic_id", "resource_id", name="uq_topic_resources_pair"),
        UniqueConstraint("id", "resource_id", name="uq_topic_resources_id_resource"),
        UniqueConstraint("id", "topic_id", "resource_id", name="uq_topic_resources_context"),
        ForeignKeyConstraint(["topic_id", "course_id"], ["course_topics.id", "course_topics.course_id"]),
        ForeignKeyConstraint(["resource_id", "course_id"], ["learning_resources.id", "learning_resources.course_id"]),
        ForeignKeyConstraint(["recommended_version_id", "resource_id"], ["resource_versions.id", "resource_versions.resource_id"]),
        CheckConstraint("learning_order > 0 AND (difficulty IS NULL OR difficulty BETWEEN 1 AND 5)", name="ck_topic_resources_instruction"),
        Index("ix_topic_resources_resource", "resource_id"),
    )


class ContentAnchor(CreatedAt, Base):
    __tablename__ = "content_anchors"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    association_id: Mapped[int]
    resource_id: Mapped[int]
    version_id: Mapped[int]
    kind: Mapped[str] = mapped_column(String(12))
    page: Mapped[int | None]
    quote: Mapped[str | None] = mapped_column(Text)
    rect: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    timestamp_ms: Mapped[int | None]
    __table_args__ = (
        ForeignKeyConstraint(["association_id", "resource_id"], ["topic_resources.id", "topic_resources.resource_id"]),
        ForeignKeyConstraint(["version_id", "resource_id"], ["resource_versions.id", "resource_versions.resource_id"]),
        UniqueConstraint("id", "association_id", "version_id", name="uq_content_anchors_context"),
        CheckConstraint("""
            (kind = 'PDF' AND page IS NOT NULL AND page > 0 AND timestamp_ms IS NULL)
            OR (kind = 'VIDEO' AND page IS NULL AND quote IS NULL AND rect IS NULL
                AND timestamp_ms IS NOT NULL AND timestamp_ms >= 0)
        """, name="ck_content_anchors_kind"),
        Index("ix_content_anchors_lookup", "association_id", "version_id"),
    )


class Question(CreatedAt, Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("course_topics.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(180))
    body: Mapped[str] = mapped_column(Text)
    association_id: Mapped[int | None]
    resource_id: Mapped[int | None]
    version_id: Mapped[int | None]
    anchor_id: Mapped[int | None]
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(["association_id", "topic_id", "resource_id"],
                             ["topic_resources.id", "topic_resources.topic_id", "topic_resources.resource_id"]),
        ForeignKeyConstraint(["version_id", "resource_id"], ["resource_versions.id", "resource_versions.resource_id"]),
        ForeignKeyConstraint(["anchor_id", "association_id", "version_id"],
                             ["content_anchors.id", "content_anchors.association_id", "content_anchors.version_id"]),
        CheckConstraint("""
            (association_id IS NULL AND resource_id IS NULL AND version_id IS NULL AND anchor_id IS NULL)
            OR (association_id IS NOT NULL AND resource_id IS NOT NULL AND version_id IS NOT NULL)
        """, name="ck_questions_resource_context"),
        Index("ix_questions_topic", "topic_id", "id"),
        Index("ix_questions_resource", "association_id", "version_id"),
    )


class Answer(CreatedAt, Base):
    __tablename__ = "answers"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_answers_question", "question_id", "id"),)


class AnswerVerification(CreatedAt, Base):
    __tablename__ = "answer_verifications"
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class Annotation(CreatedAt, Base):
    __tablename__ = "annotations"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    anchor_id: Mapped[int] = mapped_column(ForeignKey("content_anchors.id"), unique=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)


class ResourceFeedback(CreatedAt, Base):
    __tablename__ = "resource_feedback"
    association_id: Mapped[int] = mapped_column(ForeignKey("topic_resources.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    helpfulness: Mapped[int]
    difficulty: Mapped[int]
    needs_clarification: Mapped[bool] = mapped_column(Boolean, server_default=false())
    comment: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint("helpfulness BETWEEN 1 AND 5 AND difficulty BETWEEN 1 AND 5", name="ck_resource_feedback_ratings"),
    )
