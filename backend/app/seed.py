"""Load fictional courses, people and published relationships for local demos."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Course, CourseMembership, CourseRole, CourseTopic, RelationshipType, TopicRelationship, User

COURSES = [
    (
        "SOE206TC",
        "Database Development and Design",
        "Design relational databases, write SQL queries, and keep data consistent as applications grow.",
        [
            ("entity-relationship-model", "Entity–Relationship Model",
             "A conceptual model of entities, their attributes, and the relationships between them.",
             "Decide what the system must remember and how records relate before translating the model into tables and keys."),
            ("normalisation", "Normalisation",
             "The organisation of relations using functional dependencies to reduce redundancy and update anomalies.",
             "Identify candidate keys, then decompose relations as needed. Check whether the decomposition is lossless and which dependencies it preserves."),
            ("sql-join", "SQL JOIN",
             "An operation that combines rows from relations using a join condition.",
             "An inner join keeps matching rows. A left join also retains unmatched rows from the left relation and fills right-side columns with NULL."),
            ("database-transactions", "Database Transactions",
             "A unit of database work whose changes commit together or roll back together.",
             "Use transactions when an operation updates several records. Isolation governs how concurrent transactions observe and interfere with each other."),
        ],
    ),
    (
        "AIP202TC",
        "Applied Machine Learning",
        "Prepare datasets and train foundational models, from preprocessing to gradient-based optimisation.",
        [
            ("data-preprocessing", "Data Preprocessing",
             "The transformations that turn raw observations into inputs suitable for a model.",
             "Join sources on reliable keys, handle missing values, and fit data-dependent transformations on the training split to avoid leakage."),
            ("feature-scaling", "Feature Scaling",
             "The transformation of numeric features to comparable scales.",
             "Standardisation subtracts a training-set mean and divides by its standard deviation. Reuse those fitted statistics at validation and inference time."),
            ("linear-regression", "Linear Regression",
             "A model that predicts a numeric response as an affine combination of input features.",
             "Model coefficients can be estimated by minimising a loss such as the sum of squared residuals between observed and predicted values."),
            ("gradient-descent", "Gradient Descent",
             "An optimisation algorithm that iteratively moves parameters against the gradient of a loss function.",
             "Learning rate controls step size. Poorly scaled features can make progress uneven along different directions of the loss surface."),
        ],
    ),
]

PEOPLE = [
    ("lin@interlearn.example", "Dr. Lin", CourseRole.TEACHER, CourseRole.STUDENT),
    ("chen@interlearn.example", "Dr. Chen", None, CourseRole.TEACHER),
    ("maya@interlearn.example", "Maya Patel", CourseRole.STUDENT, CourseRole.STUDENT),
    ("alex@interlearn.example", "Alex Wu", CourseRole.STUDENT, CourseRole.STUDENT),
]

LINKS = [
    (("SOE206TC", "entity-relationship-model"), ("SOE206TC", "normalisation"),
     RelationshipType.PREREQUISITE_OF, "The model clarifies the entities and keys that guide relational design."),
    (("SOE206TC", "sql-join"), ("AIP202TC", "data-preprocessing"),
     RelationshipType.RELATED_TO, "SQL joins assemble source tables and labels into a training dataset."),
    (("AIP202TC", "feature-scaling"), ("AIP202TC", "data-preprocessing"),
     RelationshipType.PART_OF, "Scaling is one of the transformations in a preprocessing pipeline."),
    (("AIP202TC", "linear-regression"), ("AIP202TC", "gradient-descent"),
     RelationshipType.RELATED_TO, "Gradient descent can fit a linear regression by minimising its prediction loss."),
]


def seed_demo(db: Session) -> None:
    course_ids: dict[str, int] = {}
    topic_ids: dict[tuple[str, str], int] = {}
    for code, title, description, topics in COURSES:
        db.execute(insert(Course).values(code=code, title=title, description=description)
                   .on_conflict_do_nothing(index_elements=[Course.code]))
        course_id = db.execute(select(Course.id).where(Course.code == code)).scalar_one()
        course_ids[code] = course_id

        for position, (slug, title, definition, description) in enumerate(topics, start=1):
            db.execute(insert(CourseTopic).values(
                course_id=course_id, slug=slug, title=title, definition=definition,
                description=description, position=position,
            ).on_conflict_do_nothing(constraint="uq_course_topics_course_slug"))
            topic_ids[code, slug] = db.execute(select(CourseTopic.id).where(
                CourseTopic.course_id == course_id, CourseTopic.slug == slug,
            )).scalar_one()

    for email, display_name, database_role, machine_learning_role in PEOPLE:
        db.execute(insert(User).values(email=email, display_name=display_name)
                   .on_conflict_do_nothing(index_elements=[User.email]))
        user_id = db.execute(select(User.id).where(User.email == email)).scalar_one()
        for code, role in (("SOE206TC", database_role), ("AIP202TC", machine_learning_role)):
            if role is not None:
                db.execute(insert(CourseMembership).values(
                    user_id=user_id, course_id=course_ids[code], role=role,
                ).on_conflict_do_nothing(index_elements=[CourseMembership.user_id, CourseMembership.course_id]))

    for source, target, relation_type, explanation in LINKS:
        source_id, target_id = topic_ids[source], topic_ids[target]
        if relation_type == RelationshipType.RELATED_TO:
            source_id, target_id = sorted((source_id, target_id))
        db.execute(insert(TopicRelationship).values(
            source_topic_id=source_id, target_topic_id=target_id,
            relation_type=relation_type, explanation=explanation, is_example=source[0] != target[0],
        ).on_conflict_do_nothing(constraint="uq_topic_relationships_endpoints_type"))


if __name__ == "__main__":
    with SessionLocal.begin() as session:
        seed_demo(session)
    print("Demo data is ready.")
