"""add versioned material imports and review candidates."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0006_material_imports'
down_revision = '0005_allow_week_zero'
branch_labels = None
depends_on = None

EXTERNAL_SOURCE = """
    source_url IS NOT NULL AND storage_key IS NULL AND sha256 IS NULL
    AND byte_size IS NULL AND page_count IS NULL
"""
HOSTED_PDF = """
    storage_key ~ '^[0-9a-f]{32}[.]pdf$' AND page_count IS NOT NULL
    AND page_count > 0 AND media_type = 'application/pdf'
"""
HOSTED_OFFICE = """
    page_count IS NULL AND (
        (storage_key ~ '^[0-9a-f]{32}[.]pptx$'
            AND media_type = 'application/vnd.openxmlformats-officedocument.presentationml.presentation')
        OR (storage_key ~ '^[0-9a-f]{32}[.]docx$'
            AND media_type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    )
"""


def set_hosted_formats(formats: str) -> None:
    op.drop_constraint('ck_resource_versions_source', 'resource_versions', type_='check')
    op.create_check_constraint('ck_resource_versions_source', 'resource_versions', f"""
        ({EXTERNAL_SOURCE})
        OR (source_url IS NULL AND storage_key IS NOT NULL
            AND sha256 IS NOT NULL AND octet_length(sha256) = 32
            AND byte_size IS NOT NULL AND byte_size > 0 AND ({formats}))
    """)


def upgrade() -> None:
    set_hosted_formats(f"({HOSTED_PDF}) OR ({HOSTED_OFFICE})")
    op.create_table('material_imports',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('resource_id', sa.Integer(), nullable=False),
    sa.Column('version_id', sa.Integer(), nullable=False),
    sa.Column('importer_id', sa.Integer(), nullable=False),
    sa.Column('digest', sa.LargeBinary(length=32), nullable=False),
    sa.Column('filename', sa.String(length=200), nullable=False),
    sa.Column('teaching_week', sa.Integer(), nullable=True),
    sa.Column('material_type', sa.String(length=16), nullable=False),
    sa.Column('origin', sa.String(length=24), nullable=False),
    sa.Column('locator_type', sa.String(length=10), nullable=False),
    sa.Column('sections', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('revision', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("locator_type IN ('PAGE','SLIDE','SECTION')", name='ck_material_locator'),
    sa.CheckConstraint("material_type IN ('LECTURE','LAB','SUPPLEMENTARY')", name='ck_material_type'),
    sa.CheckConstraint("origin IN ('UPLOAD','SOE206TC_LECTURE')", name='ck_material_origin'),
    sa.CheckConstraint('teaching_week BETWEEN 0 AND 53', name='ck_material_week'),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ),
    sa.ForeignKeyConstraint(['importer_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['resource_id', 'course_id'], ['learning_resources.id', 'learning_resources.course_id'], ),
    sa.ForeignKeyConstraint(['version_id', 'resource_id'], ['resource_versions.id', 'resource_versions.resource_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('course_id', 'digest', 'material_type', 'teaching_week', name='uq_material_upload', postgresql_nulls_not_distinct=True)
    )
    op.create_index('ix_material_imports_resource_id', 'material_imports', ['resource_id'])
    op.create_table('material_topic_candidates',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('batch_id', sa.Integer(), nullable=False),
    sa.Column('locator', sa.Integer(), nullable=True),
    sa.Column('confidence', sa.String(length=16), nullable=False),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('definition', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('teaching_weeks', postgresql.ARRAY(sa.Integer()), nullable=False),
    sa.Column('suggested_slug', sa.String(length=120), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('action', sa.String(length=8), nullable=False),
    sa.Column('target_topic_id', sa.Integer(), nullable=True),
    sa.Column('target_revision', sa.Integer(), nullable=True),
    sa.Column('merge_into_id', sa.Integer(), nullable=True),
    sa.Column('published_topic_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("action IN ('CREATE','LINK','UPDATE','MERGE')", name='ck_material_topic_action'),
    sa.CheckConstraint("status IN ('DRAFT','PENDING','PUBLISHED','REJECTED')", name='ck_material_topic_status'),
    sa.CheckConstraint('0 <= ALL(teaching_weeks) AND 53 >= ALL(teaching_weeks) AND array_position(teaching_weeks, NULL) IS NULL', name='ck_candidate_weeks'),
    sa.CheckConstraint('locator > 0', name='ck_candidate_locator'),
    sa.ForeignKeyConstraint(['batch_id'], ['material_imports.id'], ),
    sa.ForeignKeyConstraint(['merge_into_id', 'batch_id'], ['material_topic_candidates.id', 'material_topic_candidates.batch_id'], ),
    sa.ForeignKeyConstraint(['published_topic_id'], ['course_topics.id'], ),
    sa.ForeignKeyConstraint(['target_topic_id'], ['course_topics.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'batch_id', name='uq_material_candidate_id_batch')
    )
    op.create_index(op.f('ix_material_topic_candidates_batch_id'), 'material_topic_candidates', ['batch_id'], unique=False)
    op.create_table('material_relation_candidates',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('batch_id', sa.Integer(), nullable=False),
    sa.Column('source_candidate_id', sa.Integer(), nullable=True),
    sa.Column('target_candidate_id', sa.Integer(), nullable=True),
    sa.Column('source_topic_id', sa.Integer(), nullable=True),
    sa.Column('target_topic_id', sa.Integer(), nullable=True),
    sa.Column('source_revision', sa.Integer(), nullable=True),
    sa.Column('target_revision', sa.Integer(), nullable=True),
    sa.Column('relation_type', sa.String(length=24), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('published_relationship_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("relation_type IN ('PREREQUISITE_OF','PART_OF','RELATED_TO')", name='ck_material_relation_type'),
    sa.CheckConstraint("status IN ('DRAFT','PENDING','PUBLISHED','REJECTED')", name='ck_material_relation_status'),
    sa.CheckConstraint('num_nonnulls(source_candidate_id, source_topic_id) = 1 AND num_nonnulls(target_candidate_id, target_topic_id) = 1', name='ck_material_relation_endpoints'),
    sa.ForeignKeyConstraint(['batch_id'], ['material_imports.id'], ),
    sa.ForeignKeyConstraint(['published_relationship_id'], ['topic_relationships.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_candidate_id', 'batch_id'], ['material_topic_candidates.id', 'material_topic_candidates.batch_id'], ),
    sa.ForeignKeyConstraint(['source_topic_id'], ['course_topics.id'], ),
    sa.ForeignKeyConstraint(['target_candidate_id', 'batch_id'], ['material_topic_candidates.id', 'material_topic_candidates.batch_id'], ),
    sa.ForeignKeyConstraint(['target_topic_id'], ['course_topics.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_material_relation_candidates_batch_id'), 'material_relation_candidates', ['batch_id'], unique=False)
    op.create_table('topic_source_references',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.Column('batch_id', sa.Integer(), nullable=False),
    sa.Column('candidate_id', sa.Integer(), nullable=False),
    sa.Column('locator', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['batch_id'], ['material_imports.id'], ),
    sa.ForeignKeyConstraint(['candidate_id', 'batch_id'], ['material_topic_candidates.id', 'material_topic_candidates.batch_id'], ),
    sa.ForeignKeyConstraint(['topic_id'], ['course_topics.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('topic_id', 'batch_id', 'locator', name='uq_topic_material_locator', postgresql_nulls_not_distinct=True)
    )
    op.create_index('ix_topic_source_batch', 'topic_source_references', ['batch_id'], unique=False)


def downgrade() -> None:
    # Downgrade is rejected if Office versions exist. Preserve their immutable records.
    set_hosted_formats(HOSTED_PDF)
    op.drop_index('ix_topic_source_batch', table_name='topic_source_references')
    op.drop_table('topic_source_references')
    op.drop_index(op.f('ix_material_relation_candidates_batch_id'), table_name='material_relation_candidates')
    op.drop_table('material_relation_candidates')
    op.drop_index(op.f('ix_material_topic_candidates_batch_id'), table_name='material_topic_candidates')
    op.drop_table('material_topic_candidates')
    op.drop_index('ix_material_imports_resource_id', table_name='material_imports')
    op.drop_table('material_imports')
