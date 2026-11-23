"""Add fictional learning materials without resetting existing course content."""

import os

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.collaboration_models import LearningResource, TopicResource
from app.collaboration_schemas import ExternalResource, RecommendResource
from app.db import SessionLocal
from app.knowledge_queries import require_course, require_topic
from app.models import CourseTopic, User
from app.resources import recommend


def seed_collaboration(db, frontend_origin: str) -> None:
    database = require_course(db, "SOE206TC")
    machine_learning = require_course(db, "AIP202TC")
    db.execute(insert(CourseTopic).values(
        course_id=database.id, slug="join-cardinality", title="Join Cardinality",
        definition="The number of rows produced by matching input relations.",
        description="A non-unique join key can match several rows. Compare the number of matches before and after a join.",
        position=5,
    ).on_conflict_do_nothing(constraint="uq_course_topics_course_slug"))

    samples = [
        (database, "sql-join", "lin", "SQL JOIN walkthrough", "VIDEO", "video/mp4",
         f"{frontend_origin.rstrip('/')}/demo/sql-join.mp4", 12000),
        (database, "sql-join", "lin", "PostgreSQL guide to joins", "WEBSITE", "text/html",
         "https://www.postgresql.org/docs/17/tutorial-join.html", None),
        (machine_learning, "data-preprocessing", "chen", "Preprocessing data", "WEBSITE", "text/html",
         "https://scikit-learn.org/stable/modules/preprocessing.html", None),
    ]
    for course, slug, teacher, title, kind, media, source, duration in samples:
        topic = require_topic(db, course, slug)
        actor = db.scalar(select(User).where(User.email == f"{teacher}@interlearn.example"))
        exists = db.scalar(select(TopicResource.id).join(
            LearningResource, LearningResource.id == TopicResource.resource_id,
        ).where(TopicResource.topic_id == topic.id, LearningResource.title == title))
        if exists is None:
            recommend(db, course, topic, actor, RecommendResource(
                rationale="Simulated teaching material for the InterLearn demonstration.",
                external=ExternalResource(title=title, kind=kind, media_type=media,
                                          source_url=source, duration_ms=duration),
            ))


if __name__ == "__main__":
    with SessionLocal.begin() as session:
        seed_collaboration(session, os.getenv("INTERLEARN_DEMO_FRONTEND_ORIGIN", "http://127.0.0.1:5173"))
    print("Collaborative learning examples are ready.")
