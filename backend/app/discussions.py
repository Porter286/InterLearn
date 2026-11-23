"""Course-private questions, answers, and immutable resource locations."""

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session, aliased

from app.auth import Actor, DbSession, require_teacher
from app.collaboration_models import Annotation, Answer, AnswerVerification, ContentAnchor, Question
from app.collaboration_schemas import AnchorInput, AnnotationInput, Id, QuestionCreate, QuestionFields, TextPost
from app.knowledge import commit_changes
from app.models import CourseTopic, User
from app.provenance import audit
from app.resources import ASSOCIATION_ROUTE, association_for, topic_access, version_for

router = APIRouter(prefix="/courses", tags=["discussion"])
QUESTIONS = "/{code}/topics/{slug}/questions"
QUESTION = QUESTIONS + "/{question_id}"
ANSWER = QUESTION + "/answers/{answer_id}"
ANNOTATIONS = ASSOCIATION_ROUTE + "/versions/{version_id}/annotations"
ANCHORS = ASSOCIATION_ROUTE + "/versions/{version_id}/anchors"


def require_question(db: Session, topic: CourseTopic, question_id: int, *, lock=False) -> Question:
    query = select(Question).where(Question.id == question_id, Question.topic_id == topic.id,
                                   Question.deleted_at.is_(None))
    question = db.scalar(query.with_for_update() if lock else query)
    if question is None:
        raise HTTPException(404, "Question not found for this topic.")
    return question


def require_answer(db: Session, question: Question, answer_id: int) -> Answer:
    answer = db.scalar(select(Answer).where(Answer.id == answer_id, Answer.question_id == question.id,
                                           Answer.deleted_at.is_(None)).with_for_update())
    if answer is None:
        raise HTTPException(404, "Answer not found for this question.")
    return answer


def require_author(record: Question | Answer, actor: User):
    if record.author_id != actor.id:
        raise HTTPException(403, "Only the author may edit or remove this post.")


def anchor_data(anchor: ContentAnchor) -> dict:
    return {"id": anchor.id, "kind": anchor.kind, "page": anchor.page, "quote": anchor.quote,
            "rect": anchor.rect, "timestamp_ms": anchor.timestamp_ms,
            "version_id": anchor.version_id, "association_id": anchor.association_id}


def make_anchor(db: Session, association, version, data: AnchorInput) -> ContentAnchor:
    if data.kind == "PDF" and (not version.page_count or data.page > version.page_count):
        raise HTTPException(422, "The page is outside this hosted PDF version.")
    if data.kind == "VIDEO":
        if not version.media_type.startswith("video/"):
            raise HTTPException(422, "Timestamp anchors require a directly playable video version.")
        if version.duration_ms is not None and data.timestamp_ms > version.duration_ms:
            raise HTTPException(422, "The timestamp exceeds this video version's duration.")
    anchor = ContentAnchor(association_id=association.id, resource_id=association.resource_id,
                           version_id=version.id, **data.model_dump(mode="json"))
    db.add(anchor)
    db.flush()
    return anchor


def describe_question(db: Session, actor: User, item: Question, author: str):
    anchor = db.get(ContentAnchor, item.anchor_id) if item.anchor_id else None
    return {
        "id": item.id, "title": item.title, "body": item.body, "author": author,
        "created_at": item.created_at, "updated_at": item.updated_at, "can_edit": item.author_id == actor.id,
        "association_id": item.association_id, "version_id": item.version_id,
        "anchor": anchor_data(anchor) if anchor else None,
    }


def describe_answer(answer: Answer, actor: User, author: str, teacher=None, verified_at=None):
    return {
        "id": answer.id, "body": answer.body, "author": author, "can_edit": answer.author_id == actor.id,
        "created_at": answer.created_at, "updated_at": answer.updated_at,
        "verification": {"teacher": teacher, "created_at": verified_at} if verified_at else None,
    }


@router.get(QUESTIONS)
def list_questions(code: str, slug: str, actor: Actor, db: DbSession,
                   association_id: Id | None = None, version_id: Id | None = None):
    _, topic = topic_access(db, actor, code, slug)
    if association_id is not None:
        association = association_for(db, topic, association_id)
        if version_id is not None:
            version_for(db, association, version_id)
    elif version_id is not None:
        raise HTTPException(422, "A resource recommendation is required with a version filter.")
    query = select(Question, User.display_name).join(User, User.id == Question.author_id).where(
        Question.topic_id == topic.id, Question.deleted_at.is_(None),
    )
    if association_id is not None:
        query = query.where(Question.association_id == association_id)
    if version_id is not None:
        query = query.where(Question.version_id == version_id)
    return [describe_question(db, actor, question, author) for question, author in
            db.execute(query.order_by(Question.id.desc()).limit(100))]


@router.post(QUESTIONS, status_code=201)
def post_question(code: str, slug: str, data: QuestionCreate, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        question = Question(topic_id=topic.id, author_id=actor.id, title=data.title, body=data.body)
        if context := data.resource:
            association = association_for(db, topic, context.association_id)
            version = version_for(db, association, context.version_id)
            question.association_id, question.resource_id = association.id, association.resource_id
            question.version_id = version.id
            if context.anchor:
                question.anchor_id = make_anchor(db, association, version, context.anchor).id
        db.add(question)
        db.flush()
        return describe_question(db, actor, question, actor.display_name)


@router.get(QUESTION)
def question_detail(code: str, slug: str, question_id: Id, actor: Actor, db: DbSession):
    _, topic = topic_access(db, actor, code, slug)
    question = require_question(db, topic, question_id)
    reviewer = aliased(User)
    answers = db.execute(select(
        Answer, User.display_name, reviewer.display_name, AnswerVerification.created_at,
    ).join(User, User.id == Answer.author_id)
      .outerjoin(AnswerVerification, (AnswerVerification.answer_id == Answer.id) &
                 (AnswerVerification.revision == Answer.revision))
      .outerjoin(reviewer, reviewer.id == AnswerVerification.teacher_id)
      .where(Answer.question_id == question.id, Answer.deleted_at.is_(None)).order_by(Answer.id))
    post = describe_question(db, actor, question, db.get(User, question.author_id).display_name)
    post["answers"] = [describe_answer(answer, actor, author, teacher, when)
                       for answer, author, teacher, when in answers]
    return post


@router.put(QUESTION)
def edit_question(code: str, slug: str, question_id: Id, data: QuestionFields, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        question = require_question(db, topic, question_id, lock=True)
        require_author(question, actor)
        question.title, question.body = data.title, data.body
        question.updated_at = datetime.now(timezone.utc)
        return describe_question(db, actor, question, actor.display_name)


@router.delete(QUESTION, status_code=204)
def remove_question(code: str, slug: str, question_id: Id, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        question = require_question(db, topic, question_id, lock=True)
        require_author(question, actor)
        question.deleted_at = datetime.now(timezone.utc)
    return Response(status_code=204)


@router.post(QUESTION + "/answers", status_code=201)
def post_answer(code: str, slug: str, question_id: Id, data: TextPost, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        question = require_question(db, topic, question_id, lock=True)
        answer = Answer(question_id=question.id, author_id=actor.id, body=data.body)
        db.add(answer)
        db.flush()
        return describe_answer(answer, actor, actor.display_name)


@router.put(ANSWER)
def edit_answer(code: str, slug: str, question_id: Id, answer_id: Id, data: TextPost, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        answer = require_answer(db, require_question(db, topic, question_id, lock=True), answer_id)
        require_author(answer, actor)
        if answer.body != data.body:
            answer.body = data.body
            answer.revision += 1
            answer.updated_at = datetime.now(timezone.utc)
        return describe_answer(answer, actor, actor.display_name)


@router.delete(ANSWER, status_code=204)
def remove_answer(code: str, slug: str, question_id: Id, answer_id: Id, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        answer = require_answer(db, require_question(db, topic, question_id, lock=True), answer_id)
        require_author(answer, actor)
        answer.deleted_at = datetime.now(timezone.utc)
    return Response(status_code=204)


@router.post(ANSWER + "/verify")
def verify_answer(code: str, slug: str, question_id: Id, answer_id: Id, actor: Actor, db: DbSession):
    with commit_changes(db):
        course, topic = topic_access(db, actor, code, slug, teacher=True)
        question = require_question(db, topic, question_id, lock=True)
        answer = require_answer(db, question, answer_id)
        verification = db.get(AnswerVerification, (answer.id, answer.revision))
        if verification is None:
            verification = AnswerVerification(answer_id=answer.id, revision=answer.revision, teacher_id=actor.id)
            db.add(verification)
            audit(db, course.id, actor.id, "ANSWER_VERIFIED", "answer", answer.id,
                  question_id=question.id, revision=answer.revision)
            db.flush()
        return {"teacher": db.get(User, verification.teacher_id).display_name, "created_at": verification.created_at}


ANCHOR_LOOKUP = text("""
    SELECT annotation.id, annotation.body, annotation.created_at, author.display_name AS author,
           jsonb_build_object('id', anchor.id, 'kind', anchor.kind, 'page', anchor.page,
             'quote', anchor.quote, 'rect', anchor.rect, 'timestamp_ms', anchor.timestamp_ms,
             'version_id', anchor.version_id, 'association_id', anchor.association_id) AS anchor
    FROM content_anchors AS anchor
    JOIN annotations AS annotation ON annotation.anchor_id = anchor.id
    JOIN users AS author ON author.id = annotation.author_id
    WHERE anchor.association_id = :association_id AND anchor.version_id = :version_id
      AND (CAST(:page AS integer) IS NULL OR anchor.page = :page)
    ORDER BY anchor.page, annotation.id
""")


@router.get(ANNOTATIONS)
def annotations(code: str, slug: str, association_id: Id, version_id: Id, actor: Actor, db: DbSession,
                page: Id | None = None):
    _, topic = topic_access(db, actor, code, slug)
    association = association_for(db, topic, association_id)
    version_for(db, association, version_id)
    return [dict(row) for row in db.execute(ANCHOR_LOOKUP, {
        "association_id": association.id, "version_id": version_id, "page": page,
    }).mappings()]


@router.get(ANCHORS)
def version_anchors(code: str, slug: str, association_id: Id, version_id: Id, actor: Actor, db: DbSession):
    _, topic = topic_access(db, actor, code, slug)
    association = association_for(db, topic, association_id)
    version_for(db, association, version_id)
    in_question = select(Question.id).where(Question.anchor_id == ContentAnchor.id, Question.deleted_at.is_(None)).exists()
    in_annotation = select(Annotation.id).where(Annotation.anchor_id == ContentAnchor.id).exists()
    anchors = db.scalars(select(ContentAnchor).where(
        ContentAnchor.association_id == association.id, ContentAnchor.version_id == version_id,
        in_question | in_annotation,
    ).order_by(ContentAnchor.id))
    return [anchor_data(anchor) for anchor in anchors]


@router.post(ANNOTATIONS, status_code=201)
def post_annotation(code: str, slug: str, association_id: Id, version_id: Id,
                    data: AnnotationInput, actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug)
        association = association_for(db, topic, association_id)
        version = version_for(db, association, version_id)
        anchor = make_anchor(db, association, version, data.anchor)
        annotation = Annotation(anchor_id=anchor.id, author_id=actor.id, body=data.body)
        db.add(annotation)
        db.flush()
        return {"id": annotation.id, "body": annotation.body, "author": actor.display_name,
                "created_at": annotation.created_at, "anchor": anchor_data(anchor)}
