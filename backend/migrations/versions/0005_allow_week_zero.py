"""Allow Week 0 as a teaching-week assignment."""

from alembic import op

revision = "0005_allow_week_zero"
down_revision = "0004_weeks_and_rationale"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_topic_teaching_week_range", "topic_teaching_weeks", type_="check")
    op.create_check_constraint("ck_topic_teaching_week_range", "topic_teaching_weeks", "week BETWEEN 0 AND 53")


def downgrade() -> None:
    # PostgreSQL rejects the downgrade if Week 0 assignments still exist.
    op.drop_constraint("ck_topic_teaching_week_range", "topic_teaching_weeks", type_="check")
    op.create_check_constraint("ck_topic_teaching_week_range", "topic_teaching_weeks", "week BETWEEN 1 AND 53")
