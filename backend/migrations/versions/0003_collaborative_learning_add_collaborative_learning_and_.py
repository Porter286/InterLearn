"""Add collaborative learning and governance."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0003_collaborative_learning'
down_revision = '0002_knowledge_network'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('course_topics', sa.Column('revision', sa.Integer(), server_default=sa.text('1'), nullable=False))
    op.create_unique_constraint('uq_course_topics_id_course', 'course_topics', ['id', 'course_id'])
    op.create_table('audit_events',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=True),
    sa.Column('action', sa.String(length=48), nullable=False),
    sa.Column('entity_type', sa.String(length=32), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_audit_course_id', 'audit_events', ['course_id', 'id'], unique=False)
    op.create_table('knowledge_proposals',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('origin_course_id', sa.Integer(), nullable=False),
    sa.Column('proposer_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=24), server_default='PENDING', nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('rationale', sa.Text(), nullable=False),
    sa.Column('outcome', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('outcome_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'APPROVED') = (outcome IS NOT NULL)", name='ck_proposals_outcome'),
    sa.CheckConstraint("jsonb_typeof(payload) = 'object' AND jsonb_typeof(snapshot) = 'object'", name='ck_proposals_payload'),
    sa.CheckConstraint("kind IN ('CREATE_TOPIC','UPDATE_TOPIC','CREATE_RELATIONSHIP','UPDATE_RELATIONSHIP','RESOURCE_RECOMMENDATION')", name='ck_proposals_kind'),
    sa.CheckConstraint("status IN ('PENDING','PARTIALLY_APPROVED','APPROVED','REJECTED','STALE')", name='ck_proposals_status'),
    sa.ForeignKeyConstraint(['origin_course_id'], ['courses.id'], ),
    sa.ForeignKeyConstraint(['proposer_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_proposals_proposer', 'knowledge_proposals', ['proposer_id', 'id'], unique=False)
    op.create_table('learning_resources',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('creator_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=180), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('PDF','VIDEO','CODE','WEBSITE','OTHER')", name='ck_resources_kind'),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ),
    sa.ForeignKeyConstraint(['creator_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'course_id', name='uq_resources_id_course')
    )
    op.create_index('ix_resources_course', 'learning_resources', ['course_id'], unique=False)
    op.create_table('proposal_scopes',
    sa.Column('proposal_id', sa.Integer(), nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ),
    sa.ForeignKeyConstraint(['proposal_id'], ['knowledge_proposals.id'], ),
    sa.PrimaryKeyConstraint('proposal_id', 'course_id')
    )
    op.create_index('ix_proposal_scopes_course', 'proposal_scopes', ['course_id', 'proposal_id'], unique=False)
    op.create_table('resource_versions',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('resource_id', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('creator_id', sa.Integer(), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=True),
    sa.Column('storage_key', sa.String(length=40), nullable=True),
    sa.Column('media_type', sa.String(length=100), nullable=False),
    sa.Column('sha256', sa.LargeBinary(length=32), nullable=True),
    sa.Column('byte_size', sa.Integer(), nullable=True),
    sa.Column('page_count', sa.Integer(), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("\n            (source_url IS NOT NULL AND storage_key IS NULL AND sha256 IS NULL AND byte_size IS NULL AND page_count IS NULL)\n            OR (source_url IS NULL AND storage_key ~ '^[0-9a-f]{32}[.]pdf$' AND storage_key IS NOT NULL\n                AND sha256 IS NOT NULL AND octet_length(sha256) = 32\n                AND byte_size IS NOT NULL AND byte_size > 0 AND page_count IS NOT NULL AND page_count > 0\n                AND media_type = 'application/pdf')\n        ", name='ck_resource_versions_source'),
    sa.CheckConstraint('version > 0 AND (duration_ms IS NULL OR duration_ms >= 0)', name='ck_resource_versions_numbers'),
    sa.ForeignKeyConstraint(['creator_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['resource_id'], ['learning_resources.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'resource_id', name='uq_resource_versions_id_resource'),
    sa.UniqueConstraint('resource_id', 'version', name='uq_resource_version_number'),
    sa.UniqueConstraint('storage_key')
    )
    op.create_table('topic_versions',
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('definition', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('editor_id', sa.Integer(), nullable=True),
    sa.Column('proposal_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['editor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['proposal_id'], ['knowledge_proposals.id'], ),
    sa.ForeignKeyConstraint(['topic_id'], ['course_topics.id'], ),
    sa.PrimaryKeyConstraint('topic_id', 'version')
    )
    op.create_table('proposal_reviews',
    sa.Column('proposal_id', sa.Integer(), nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('reviewer_id', sa.Integer(), nullable=False),
    sa.Column('decision', sa.String(length=12), nullable=False),
    sa.Column('comment', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("decision IN ('APPROVED','REJECTED')", name='ck_proposal_reviews_decision'),
    sa.ForeignKeyConstraint(['proposal_id', 'course_id'], ['proposal_scopes.proposal_id', 'proposal_scopes.course_id'], ),
    sa.ForeignKeyConstraint(['reviewer_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('proposal_id', 'course_id')
    )
    op.create_table('topic_resources',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.Column('resource_id', sa.Integer(), nullable=False),
    sa.Column('recommended_version_id', sa.Integer(), nullable=False),
    sa.Column('recommender_id', sa.Integer(), nullable=False),
    sa.Column('proposal_id', sa.Integer(), nullable=True),
    sa.Column('rationale', sa.Text(), nullable=False),
    sa.Column('learning_order', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('difficulty', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('learning_order > 0 AND (difficulty IS NULL OR difficulty BETWEEN 1 AND 5)', name='ck_topic_resources_instruction'),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ),
    sa.ForeignKeyConstraint(['proposal_id'], ['knowledge_proposals.id'], ),
    sa.ForeignKeyConstraint(['recommended_version_id', 'resource_id'], ['resource_versions.id', 'resource_versions.resource_id'], ),
    sa.ForeignKeyConstraint(['recommender_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['resource_id', 'course_id'], ['learning_resources.id', 'learning_resources.course_id'], ),
    sa.ForeignKeyConstraint(['topic_id', 'course_id'], ['course_topics.id', 'course_topics.course_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'resource_id', name='uq_topic_resources_id_resource'),
    sa.UniqueConstraint('id', 'topic_id', 'resource_id', name='uq_topic_resources_context'),
    sa.UniqueConstraint('topic_id', 'resource_id', name='uq_topic_resources_pair')
    )
    op.create_index('ix_topic_resources_resource', 'topic_resources', ['resource_id'], unique=False)
    op.create_table('content_anchors',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('association_id', sa.Integer(), nullable=False),
    sa.Column('resource_id', sa.Integer(), nullable=False),
    sa.Column('version_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('page', sa.Integer(), nullable=True),
    sa.Column('quote', sa.Text(), nullable=True),
    sa.Column('rect', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('timestamp_ms', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("\n            (kind = 'PDF' AND page IS NOT NULL AND page > 0 AND timestamp_ms IS NULL)\n            OR (kind = 'VIDEO' AND page IS NULL AND quote IS NULL AND rect IS NULL\n                AND timestamp_ms IS NOT NULL AND timestamp_ms >= 0)\n        ", name='ck_content_anchors_kind'),
    sa.ForeignKeyConstraint(['association_id', 'resource_id'], ['topic_resources.id', 'topic_resources.resource_id'], ),
    sa.ForeignKeyConstraint(['version_id', 'resource_id'], ['resource_versions.id', 'resource_versions.resource_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'association_id', 'version_id', name='uq_content_anchors_context')
    )
    op.create_index('ix_content_anchors_lookup', 'content_anchors', ['association_id', 'version_id'], unique=False)
    op.create_table('resource_feedback',
    sa.Column('association_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('helpfulness', sa.Integer(), nullable=False),
    sa.Column('difficulty', sa.Integer(), nullable=False),
    sa.Column('needs_clarification', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('comment', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('helpfulness BETWEEN 1 AND 5 AND difficulty BETWEEN 1 AND 5', name='ck_resource_feedback_ratings'),
    sa.ForeignKeyConstraint(['association_id'], ['topic_resources.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('association_id', 'user_id')
    )
    op.create_table('annotations',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('anchor_id', sa.Integer(), nullable=False),
    sa.Column('author_id', sa.Integer(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['anchor_id'], ['content_anchors.id'], ),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('anchor_id')
    )
    op.create_table('questions',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.Column('author_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=180), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('association_id', sa.Integer(), nullable=True),
    sa.Column('resource_id', sa.Integer(), nullable=True),
    sa.Column('version_id', sa.Integer(), nullable=True),
    sa.Column('anchor_id', sa.Integer(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('\n            (association_id IS NULL AND resource_id IS NULL AND version_id IS NULL AND anchor_id IS NULL)\n            OR (association_id IS NOT NULL AND resource_id IS NOT NULL AND version_id IS NOT NULL)\n        ', name='ck_questions_resource_context'),
    sa.ForeignKeyConstraint(['anchor_id', 'association_id', 'version_id'], ['content_anchors.id', 'content_anchors.association_id', 'content_anchors.version_id'], ),
    sa.ForeignKeyConstraint(['association_id', 'topic_id', 'resource_id'], ['topic_resources.id', 'topic_resources.topic_id', 'topic_resources.resource_id'], ),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['topic_id'], ['course_topics.id'], ),
    sa.ForeignKeyConstraint(['version_id', 'resource_id'], ['resource_versions.id', 'resource_versions.resource_id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_questions_resource', 'questions', ['association_id', 'version_id'], unique=False)
    op.create_index('ix_questions_topic', 'questions', ['topic_id', 'id'], unique=False)
    op.create_table('answers',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('question_id', sa.Integer(), nullable=False),
    sa.Column('author_id', sa.Integer(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_answers_question', 'answers', ['question_id', 'id'], unique=False)
    op.create_table('answer_verifications',
    sa.Column('answer_id', sa.Integer(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('teacher_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['answer_id'], ['answers.id'], ),
    sa.ForeignKeyConstraint(['teacher_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('answer_id', 'revision')
    )
    op.add_column('topic_relationships', sa.Column('revision', sa.Integer(), server_default=sa.text('1'), nullable=False))
    op.add_column('topic_relationships', sa.Column('origin_proposal_id', sa.Integer(), nullable=True))
    op.create_unique_constraint('uq_relationship_origin_proposal', 'topic_relationships', ['origin_proposal_id'])
    op.create_foreign_key('fk_topic_relationship_origin_proposal', 'topic_relationships', 'knowledge_proposals', ['origin_proposal_id'], ['id'], use_alter=True)
    op.execute("""
        INSERT INTO topic_versions (topic_id, version, title, definition, description, position)
        SELECT id, revision, title, definition, description, position FROM course_topics
    """)
    op.execute("""
        CREATE FUNCTION advance_knowledge_revision() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                NEW.revision := 1;
            ELSE
                NEW.revision := OLD.revision
                  + ((to_jsonb(NEW) - 'revision') IS DISTINCT FROM (to_jsonb(OLD) - 'revision'))::integer;
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    for table in ("course_topics", "topic_relationships"):
        op.execute(f"""
            CREATE TRIGGER advance_revision BEFORE INSERT OR UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION advance_knowledge_revision()
        """)
    op.execute("""
        CREATE FUNCTION record_topic_version() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        DECLARE
            editor integer := nullif(current_setting('interlearn.actor_id', true), '')::integer;
            proposal integer := nullif(current_setting('interlearn.proposal_id', true), '')::integer;
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.revision = NEW.revision THEN RETURN NULL; END IF;
            INSERT INTO topic_versions (topic_id, version, title, definition, description, position, editor_id, proposal_id)
            VALUES (NEW.id, NEW.revision, NEW.title, NEW.definition, NEW.description, NEW.position, editor, proposal);
            IF editor IS NOT NULL THEN
                INSERT INTO audit_events (course_id, actor_id, action, entity_type, entity_id, details)
                VALUES (NEW.course_id, editor, 'TOPIC_' || TG_OP, 'topic', NEW.id,
                        jsonb_build_object('version', NEW.revision, 'previous_version', nullif(NEW.revision - 1, 0),
                                           'proposal_id', proposal));
            END IF;
            RETURN NULL;
        END;
        $$;
        CREATE TRIGGER capture_topic_version AFTER INSERT OR UPDATE ON course_topics
        FOR EACH ROW EXECUTE FUNCTION record_topic_version();
    """)
    op.execute("""
        CREATE FUNCTION reject_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Historical records are append-only' USING ERRCODE = '23514';
        END;
        $$;
    """)
    for table in ("topic_versions", "resource_versions", "content_anchors", "proposal_reviews",
                  "answer_verifications", "audit_events"):
        op.execute(f"""
            CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()
        """)


def downgrade() -> None:
    op.execute("DROP TRIGGER capture_topic_version ON course_topics")
    op.execute("DROP FUNCTION record_topic_version()")
    for table in ("course_topics", "topic_relationships"):
        op.execute(f"DROP TRIGGER advance_revision ON {table}")
    op.execute("DROP FUNCTION advance_knowledge_revision()")
    op.drop_constraint('fk_topic_relationship_origin_proposal', 'topic_relationships', type_='foreignkey')
    op.drop_constraint('uq_relationship_origin_proposal', 'topic_relationships', type_='unique')
    op.drop_column('topic_relationships', 'origin_proposal_id')
    op.drop_column('topic_relationships', 'revision')
    op.drop_table('answer_verifications')
    op.drop_index('ix_answers_question', table_name='answers')
    op.drop_table('answers')
    op.drop_index('ix_questions_topic', table_name='questions')
    op.drop_index('ix_questions_resource', table_name='questions')
    op.drop_table('questions')
    op.drop_table('annotations')
    op.drop_table('resource_feedback')
    op.drop_index('ix_content_anchors_lookup', table_name='content_anchors')
    op.drop_table('content_anchors')
    op.drop_index('ix_topic_resources_resource', table_name='topic_resources')
    op.drop_table('topic_resources')
    op.drop_table('proposal_reviews')
    op.drop_table('topic_versions')
    op.drop_table('resource_versions')
    op.drop_index('ix_proposal_scopes_course', table_name='proposal_scopes')
    op.drop_table('proposal_scopes')
    op.drop_index('ix_resources_course', table_name='learning_resources')
    op.drop_table('learning_resources')
    op.drop_index('ix_proposals_proposer', table_name='knowledge_proposals')
    op.drop_table('knowledge_proposals')
    op.drop_index('ix_audit_course_id', table_name='audit_events')
    op.drop_table('audit_events')
    op.execute("DROP FUNCTION reject_history_mutation()")
    op.drop_constraint('uq_course_topics_id_course', 'course_topics', type_='unique')
    op.drop_column('course_topics', 'revision')
