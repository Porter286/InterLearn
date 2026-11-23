"""Retire lecture imports while preserving formal resources and audit history."""

from importlib import import_module

from alembic import op

revision = "0008_retire_material_imports"
down_revision = "0007_topic_removal"
branch_labels = None
depends_on = None

LEGACY_TABLES = (
    "topic_source_references",
    "material_relation_candidates",
    "material_topic_candidates",
    "material_imports",
)
material_schema = import_module("migrations.versions.0006_material_imports_add_versioned_material_imports_and_")


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("""
        LOCK TABLE learning_resources, resource_versions, knowledge_proposals,
                   topic_resources, questions, content_anchors, material_imports,
                   material_topic_candidates, material_relation_candidates, topic_source_references
        IN ACCESS EXCLUSIVE MODE
    """)
    op.execute("""
        CREATE TEMP TABLE retired_material_versions ON COMMIT DROP AS
        SELECT DISTINCT resource_id, version_id FROM material_imports
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM topic_source_references) THEN
                RAISE EXCEPTION 'Review and archive existing topic sources before retiring material imports';
            END IF;
            IF EXISTS (
                SELECT 1
                FROM resource_versions AS v
                WHERE EXISTS (SELECT 1 FROM pg_temp.retired_material_versions AS r WHERE r.resource_id = v.resource_id)
                  AND NOT EXISTS (SELECT 1 FROM pg_temp.retired_material_versions AS r WHERE r.version_id = v.id)
            ) THEN
                RAISE EXCEPTION 'A material resource has a non-imported version';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_temp.retired_material_versions AS r
                WHERE EXISTS (SELECT 1 FROM topic_resources WHERE resource_id = r.resource_id)
                   OR EXISTS (SELECT 1 FROM questions WHERE resource_id = r.resource_id)
                   OR EXISTS (SELECT 1 FROM content_anchors WHERE resource_id = r.resource_id)
                   OR EXISTS (
                       SELECT 1 FROM knowledge_proposals AS p
                       WHERE p.payload ->> 'resource_id' = r.resource_id::text
                          OR p.snapshot #>> '{resource,id}' = r.resource_id::text
                          OR p.snapshot #>> '{resource,version_id}' = r.version_id::text
                          OR p.outcome ->> 'version_id' = r.version_id::text
                   )
            ) THEN
                RAISE EXCEPTION 'A material resource is referenced by formal course content';
            END IF;
        END
        $$;
    """)
    for table in LEGACY_TABLES:
        op.drop_table(table)

    # Keep the exclusive lock and admit only DELETEs for this transaction's exact archive pairs.
    # The shared history function and the audit trigger are never changed.
    op.execute("""
        CREATE FUNCTION pg_temp.allow_archived_material_removal() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND EXISTS (
                SELECT 1 FROM pg_temp.retired_material_versions
                WHERE (resource_id, version_id) = (OLD.resource_id, OLD.id)
            ) THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'Historical records are append-only' USING ERRCODE = '23514';
        END
        $$;
        CREATE OR REPLACE TRIGGER protect_history BEFORE UPDATE OR DELETE ON resource_versions
        FOR EACH ROW EXECUTE FUNCTION pg_temp.allow_archived_material_removal();

        DELETE FROM resource_versions AS v USING pg_temp.retired_material_versions AS r
        WHERE (v.resource_id, v.id) = (r.resource_id, r.version_id);
        DELETE FROM learning_resources AS resource
        WHERE resource.id IN (SELECT resource_id FROM pg_temp.retired_material_versions);

        CREATE OR REPLACE TRIGGER protect_history BEFORE UPDATE OR DELETE ON resource_versions
        FOR EACH ROW EXECUTE FUNCTION reject_history_mutation();
        DROP FUNCTION pg_temp.allow_archived_material_removal();
        DROP TABLE pg_temp.retired_material_versions;
    """)
    material_schema.set_hosted_formats(material_schema.HOSTED_PDF)


def downgrade() -> None:
    # Restore the 0007 structure. Historical rows and hosted files require the pre-upgrade backup.
    material_schema.upgrade()
