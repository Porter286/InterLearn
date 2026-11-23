from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Identity, Index, String, Table, Text,
    UniqueConstraint, false, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

MIN_TEACHING_WEEK = 0
MAX_TEACHING_WEEK = 53


class Base(DeclarativeBase):
    pass


class CourseRole(StrEnum):
    STUDENT = "STUDENT"
    TEACHER = "TEACHER"


class RelationshipType(StrEnum):
    PREREQUISITE_OF = "PREREQUISITE_OF"
    PART_OF = "PART_OF"
    RELATED_TO = "RELATED_TO"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    demo_password_hash: Mapped[str | None] = mapped_column(String(180))

    __table_args__ = (
        CheckConstraint("email <> '' AND email = lower(btrim(email))", name="ck_users_email"),
        CheckConstraint("btrim(display_name) <> ''", name="ck_users_display_name"),
    )


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(String(24), unique=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="ck_courses_code"),
        CheckConstraint("btrim(title) <> ''", name="ck_courses_title"),
    )


class CourseMembership(Base):
    __tablename__ = "course_memberships"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(16))

    __table_args__ = (
        CheckConstraint("role IN ('STUDENT', 'TEACHER')", name="ck_course_memberships_role"),
        Index("ix_course_memberships_course_id", "course_id"),
    )


class CourseTopic(Base):
    __tablename__ = "course_topics"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    slug: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(160))
    definition: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column()
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    teaching_week_rows: Mapped[list["TopicTeachingWeek"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True,
    )

    @property
    def teaching_weeks(self) -> list[int]:
        return sorted(row.week for row in self.teaching_week_rows)

    __table_args__ = (
        UniqueConstraint("course_id", "slug", name="uq_course_topics_course_slug"),
        UniqueConstraint("id", "course_id", name="uq_course_topics_id_course"),
        Index(
            "uq_course_topics_normalized_title",
            "course_id",
            text("lower(btrim(regexp_replace(title, '[[:space:]]+', ' ', 'g')))"),
            unique=True,
        ),
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="ck_course_topics_slug"),
        CheckConstraint("title ~ '[^[:space:]]'", name="ck_course_topics_title"),
        CheckConstraint("position > 0", name="ck_course_topics_position"),
    )


class TopicTeachingWeek(Base):
    __tablename__ = "topic_teaching_weeks"

    topic_id: Mapped[int] = mapped_column(ForeignKey("course_topics.id", ondelete="CASCADE"), primary_key=True)
    week: Mapped[int] = mapped_column(primary_key=True)

    __table_args__ = (
        CheckConstraint(
            f"week BETWEEN {MIN_TEACHING_WEEK} AND {MAX_TEACHING_WEEK}",
            name="ck_topic_teaching_week_range",
        ),
    )


class TopicRelationship(Base):
    __tablename__ = "topic_relationships"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    source_topic_id: Mapped[int] = mapped_column(ForeignKey("course_topics.id"))
    target_topic_id: Mapped[int] = mapped_column(ForeignKey("course_topics.id"))
    relation_type: Mapped[str] = mapped_column(String(24))
    explanation: Mapped[str] = mapped_column(Text)
    is_example: Mapped[bool] = mapped_column(server_default=false())
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    origin_proposal_id: Mapped[int | None] = mapped_column(ForeignKey(
        "knowledge_proposals.id", name="fk_topic_relationship_origin_proposal", use_alter=True,
    ))

    __table_args__ = (
        CheckConstraint(
            "relation_type IN ('PREREQUISITE_OF', 'PART_OF', 'RELATED_TO')",
            name="ck_topic_relationships_type",
        ),
        CheckConstraint("source_topic_id <> target_topic_id", name="ck_topic_relationships_distinct"),
        CheckConstraint(
            "relation_type <> 'RELATED_TO' OR source_topic_id < target_topic_id",
            name="ck_topic_relationships_related_order",
        ),
        UniqueConstraint(
            "source_topic_id", "target_topic_id", "relation_type",
            name="uq_topic_relationships_endpoints_type",
        ),
        Index("ix_topic_relationships_target_topic_id", "target_topic_id"),
        UniqueConstraint("origin_proposal_id", name="uq_relationship_origin_proposal"),
    )


relationship_cycle_guards = Table(
    "relationship_cycle_guards", Base.metadata,
    Column("relation_type", String(24), primary_key=True),
    Column("revision", BigInteger, nullable=False, server_default=text("0")),
)
