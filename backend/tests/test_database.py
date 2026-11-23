import pytest
from alembic import command
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from app.models import Course, CourseMembership, CourseTopic, TopicRelationship, User
from app.seed import seed_demo


def test_migration_round_trip(migrated_database):
    connection, config = migrated_database
    with connection.begin():
        command.downgrade(config, "base")
        assert set(inspect(connection).get_table_names()) == {"alembic_version"}
        command.upgrade(config, "head")
        assert set(inspect(connection).get_table_names()) >= {
            "alembic_version", "courses", "course_memberships", "course_topics",
            "topic_relationships", "users", "relationship_cycle_guards",
            "knowledge_proposals", "topic_versions", "resource_versions", "audit_events",
        }


def test_seed_is_repeatable_and_roles_are_course_specific(db):
    seed_demo(db)
    db.commit()
    counts = {model.__tablename__: db.scalar(select(func.count()).select_from(model))
              for model in (Course, CourseTopic, User, CourseMembership, TopicRelationship)}
    assert counts == {"courses": 2, "course_topics": 8, "users": 4,
                      "course_memberships": 7, "topic_relationships": 4}
    roles = dict(db.execute(
        select(Course.code, CourseMembership.role)
        .join(CourseMembership, CourseMembership.course_id == Course.id)
        .join(User, User.id == CourseMembership.user_id)
        .where(User.email == "lin@interlearn.example")
    ).all())
    assert roles == {"SOE206TC": "TEACHER", "AIP202TC": "STUDENT"}


def test_topic_name_uniqueness_is_normalized_and_scoped_to_course(db):
    database = db.scalars(select(Course).where(Course.code == "SOE206TC")).one()
    machine_learning = db.scalars(select(Course).where(Course.code == "AIP202TC")).one()
    fields = dict(slug="join-example", title="  sql\tJOIN  ", position=5,
                  definition="Demo definition", description="Demo description")
    db.add(CourseTopic(course_id=machine_learning.id, **fields))
    db.flush()
    db.add(CourseTopic(course_id=database.id, **fields))
    with pytest.raises(IntegrityError) as error:
        db.flush()
    assert error.value.orig.diag.constraint_name == "uq_course_topics_normalized_title"


@pytest.mark.parametrize(("role", "use_existing_pair", "constraint_name"), [
    ("TEACHER", True, "course_memberships_pkey"),
    ("OWNER", False, "ck_course_memberships_role"),
])
def test_membership_constraints(db, role, use_existing_pair, constraint_name):
    user = db.scalars(select(User).where(User.email == "chen@interlearn.example")).one()
    code = "AIP202TC" if use_existing_pair else "SOE206TC"
    course = db.scalars(select(Course).where(Course.code == code)).one()
    db.add(CourseMembership(user_id=user.id, course_id=course.id, role=role))
    with pytest.raises(IntegrityError) as error:
        db.flush()
    assert error.value.orig.diag.constraint_name == constraint_name


def test_course_foreign_key_rejects_orphan_topic(db):
    db.add(CourseTopic(course_id=-1, slug="orphan", title="Orphan",
                       definition="", description="", position=1))
    with pytest.raises(IntegrityError) as error:
        db.flush()
    assert error.value.orig.diag.constraint_name == "course_topics_course_id_fkey"


@pytest.mark.parametrize(("pair", "constraint_name"), [
    ("self", "ck_topic_relationships_distinct"),
    ("reversed", "ck_topic_relationships_related_order"),
    ("duplicate", "uq_topic_relationships_endpoints_type"),
])
def test_relationship_constraints(db, pair, constraint_name):
    edge = db.scalars(select(TopicRelationship).where(
        TopicRelationship.relation_type == "RELATED_TO",
    ).order_by(TopicRelationship.id)).first()
    endpoints = {
        "self": (edge.source_topic_id, edge.source_topic_id),
        "reversed": (edge.target_topic_id, edge.source_topic_id),
        "duplicate": (edge.source_topic_id, edge.target_topic_id),
    }
    source, target = endpoints[pair]
    db.add(TopicRelationship(source_topic_id=source, target_topic_id=target,
                             relation_type="RELATED_TO", explanation="Constraint test."))
    with pytest.raises(IntegrityError) as error:
        db.flush()
    assert error.value.orig.diag.constraint_name == constraint_name
