"""Preserve topic history when a teacher removes a topic."""

import sqlalchemy as sa
from alembic import op

revision = "0007_topic_removal"
down_revision = "0006_material_imports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("course_topics", sa.Column("deleted_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM course_topics WHERE deleted_at IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrading would republish removed topics.';
            END IF;
        END
        $$;
    """)
    op.drop_column("course_topics", "deleted_at")
