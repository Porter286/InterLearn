"""Add teaching week assignments and allow resources without a rationale."""

import sqlalchemy as sa
from alembic import op

revision = "0004_weeks_and_rationale"
down_revision = "0003_collaborative_learning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "topic_teaching_weeks",
        sa.Column("topic_id", sa.Integer(), sa.ForeignKey("course_topics.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("week", sa.Integer(), primary_key=True),
        sa.CheckConstraint("week BETWEEN 1 AND 53", name="ck_topic_teaching_week_range"),
    )
    op.alter_column("topic_resources", "rationale", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE topic_resources SET rationale = '' WHERE rationale IS NULL")
    op.alter_column("topic_resources", "rationale", existing_type=sa.Text(), nullable=False)
    op.drop_table("topic_teaching_weeks")
