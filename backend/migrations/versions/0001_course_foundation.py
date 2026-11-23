"""Create the course-first data model."""

import sqlalchemy as sa
from alembic import op

revision = "0001_course_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.CheckConstraint("email <> '' AND email = lower(btrim(email))", name="ck_users_email"),
        sa.CheckConstraint("btrim(display_name) <> ''", name="ck_users_display_name"),
    )
    op.create_table(
        "courses",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(24), nullable=False, unique=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="ck_courses_code"),
        sa.CheckConstraint("btrim(title) <> ''", name="ck_courses_title"),
    )
    op.create_table(
        "course_memberships",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id"), primary_key=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.CheckConstraint("role IN ('STUDENT', 'TEACHER')", name="ck_course_memberships_role"),
    )
    op.create_index("ix_course_memberships_course_id", "course_memberships", ["course_id"])
    op.create_table(
        "course_topics",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("course_id", "slug", name="uq_course_topics_course_slug"),
        sa.CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="ck_course_topics_slug"),
        sa.CheckConstraint("title ~ '[^[:space:]]'", name="ck_course_topics_title"),
        sa.CheckConstraint("position > 0", name="ck_course_topics_position"),
    )
    op.create_index(
        "uq_course_topics_normalized_title",
        "course_topics",
        ["course_id", sa.text("lower(btrim(regexp_replace(title, '[[:space:]]+', ' ', 'g')))")],
        unique=True,
    )
    op.create_table(
        "topic_relationships",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("source_topic_id", sa.Integer(), sa.ForeignKey("course_topics.id"), nullable=False),
        sa.Column("target_topic_id", sa.Integer(), sa.ForeignKey("course_topics.id"), nullable=False),
        sa.Column("relation_type", sa.String(24), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "relation_type IN ('PREREQUISITE_OF', 'PART_OF', 'RELATED_TO')",
            name="ck_topic_relationships_type",
        ),
        sa.CheckConstraint("source_topic_id <> target_topic_id", name="ck_topic_relationships_distinct"),
        sa.CheckConstraint(
            "relation_type <> 'RELATED_TO' OR source_topic_id < target_topic_id",
            name="ck_topic_relationships_related_order",
        ),
        sa.UniqueConstraint(
            "source_topic_id", "target_topic_id", "relation_type",
            name="uq_topic_relationships_endpoints_type",
        ),
    )
    op.create_index("ix_topic_relationships_target_topic_id", "topic_relationships", ["target_topic_id"])


def downgrade() -> None:
    op.drop_table("topic_relationships")
    op.drop_table("course_topics")
    op.drop_table("course_memberships")
    op.drop_table("courses")
    op.drop_table("users")
