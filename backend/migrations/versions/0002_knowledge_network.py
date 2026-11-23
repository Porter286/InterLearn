"""Add demo credentials, example provenance, and concurrent cycle protection."""

import sqlalchemy as sa
from alembic import op

revision = "0002_knowledge_network"
down_revision = "0001_course_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("demo_password_hash", sa.String(180)))
    op.add_column("topic_relationships", sa.Column(
        "is_example", sa.Boolean(), nullable=False, server_default=sa.false(),
    ))
    op.execute("""
        UPDATE topic_relationships AS edge
        SET is_example = true
        FROM course_topics AS source
        JOIN courses AS source_course ON source_course.id = source.course_id,
             course_topics AS target
        JOIN courses AS target_course ON target_course.id = target.course_id
        WHERE source.id = edge.source_topic_id AND target.id = edge.target_topic_id
          AND edge.relation_type = 'RELATED_TO'
          AND (
            (source_course.code = 'SOE206TC' AND source.slug = 'sql-join'
             AND target_course.code = 'AIP202TC' AND target.slug = 'data-preprocessing')
            OR
            (target_course.code = 'SOE206TC' AND target.slug = 'sql-join'
             AND source_course.code = 'AIP202TC' AND source.slug = 'data-preprocessing')
          )
    """)
    op.create_table(
        "relationship_cycle_guards",
        sa.Column("relation_type", sa.String(24), primary_key=True),
        sa.Column("revision", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
    )
    op.execute("""
        INSERT INTO relationship_cycle_guards (relation_type)
        VALUES ('PREREQUISITE_OF'), ('PART_OF')
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                WITH RECURSIVE reach(relation_type, origin, destination) AS (
                    SELECT relation_type, source_topic_id, target_topic_id
                    FROM topic_relationships
                    WHERE relation_type IN ('PREREQUISITE_OF', 'PART_OF')
                    UNION
                    SELECT edge.relation_type, reach.origin, edge.target_topic_id
                    FROM reach
                    JOIN topic_relationships AS edge
                      ON edge.source_topic_id = reach.destination
                     AND edge.relation_type = reach.relation_type
                )
                SELECT 1 FROM reach WHERE origin = destination
            ) THEN
                RAISE EXCEPTION 'Repair existing directed relationship cycles before upgrading';
            END IF;
        END;
        $$;
    """)
    op.execute("""
        CREATE FUNCTION check_relationship_cycle() RETURNS trigger
        LANGUAGE plpgsql VOLATILE SET search_path FROM CURRENT AS $$
        BEGIN
            -- A row update serializes concurrent additions of this type and forces
            -- stale transactions at stronger isolation levels to retry.
            UPDATE relationship_cycle_guards
            SET revision = revision + 1
            WHERE relation_type = NEW.relation_type;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Missing cycle guard for %', NEW.relation_type;
            END IF;

            IF EXISTS (
                WITH RECURSIVE reachable(topic_id) AS (
                    SELECT NEW.target_topic_id
                    UNION
                    SELECT edge.target_topic_id
                    FROM reachable
                    JOIN topic_relationships AS edge ON edge.source_topic_id = reachable.topic_id
                    WHERE edge.relation_type = NEW.relation_type
                )
                SELECT 1 FROM reachable WHERE topic_id = NEW.source_topic_id
            ) THEN
                RAISE EXCEPTION 'Relationship would create a % cycle', NEW.relation_type
                    USING ERRCODE = '23514', CONSTRAINT = 'ck_topic_relationships_acyclic';
            END IF;
            RETURN NULL;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER enforce_relationship_acyclicity
        AFTER INSERT OR UPDATE OF source_topic_id, target_topic_id, relation_type
        ON topic_relationships FOR EACH ROW
        WHEN (NEW.relation_type IN ('PREREQUISITE_OF', 'PART_OF'))
        EXECUTE FUNCTION check_relationship_cycle()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER enforce_relationship_acyclicity ON topic_relationships")
    op.execute("DROP FUNCTION check_relationship_cycle()")
    op.drop_table("relationship_cycle_guards")
    op.drop_column("topic_relationships", "is_example")
    op.drop_column("users", "demo_password_hash")
