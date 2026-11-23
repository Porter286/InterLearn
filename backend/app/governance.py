"""Reviewed proposals and atomic publication of official course knowledge."""

import json

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from app.auth import Actor, DbSession, require_member, require_teacher
from app.collaboration_models import KnowledgeProposal, LearningResource, ProposalReview, ProposalScope
from app.collaboration_schemas import Id, ProposalCreate, RecommendResource, ReviewInput
from app.governance_queries import APPROVALS_COMPLETE, SNAPSHOT_CHANGED
from app.knowledge import commit_changes, store_edge
from app.knowledge_queries import require_course
from app.models import Course, CourseMembership, CourseRole, CourseTopic, TopicRelationship, User
from app.provenance import audit, topic_actor
from app.resources import latest_version, recommend, resource_for
from app.schemas import GraphEdge, RelationshipWrite

router = APIRouter(tags=["knowledge governance"])
OPEN_STATES = {"PENDING", "PARTIALLY_APPROVED"}
RELATIONSHIPS = {"CREATE_RELATIONSHIP", "UPDATE_RELATIONSHIP"}


def get_topic(db: Session, topic_id: int) -> CourseTopic:
    topic = db.scalar(select(CourseTopic).where(CourseTopic.id == topic_id, CourseTopic.deleted_at.is_(None))
                      .with_for_update(read=True, key_share=True))
    if topic is None:
        raise HTTPException(404, "Proposed topic does not exist.")
    return topic


def prepare_snapshot(db: Session, course: Course, data: ProposalCreate) -> tuple[set[int], dict]:
    scopes = {course.id}
    snapshot = {"topics": {}}
    change = data.change
    if data.kind in RELATIONSHIPS:
        source = get_topic(db, change.source_topic_id)
        target = get_topic(db, change.target_topic_id)
        if source.id == target.id:
            raise HTTPException(422, "A topic cannot be related to itself.")
        scopes = {source.course_id, target.course_id}
        if course.id not in scopes:
            raise HTTPException(422, "Use one of the affected courses as the proposal's originating course.")
        snapshot["topics"] = {str(topic.id): topic.revision for topic in (source, target)}
        if data.kind == "UPDATE_RELATIONSHIP":
            edge = db.get(TopicRelationship, change.relationship_id)
            if edge is None or {source.id, target.id} != {edge.source_topic_id, edge.target_topic_id}:
                raise HTTPException(422, "Relationship updates must retain the two existing endpoints.")
            if edge.is_example:
                raise HTTPException(403, "This preloaded relationship is read-only.")
            snapshot["edge"] = {"id": edge.id, "revision": edge.revision}
    elif data.kind in {"UPDATE_TOPIC", "RESOURCE_RECOMMENDATION"}:
        topic = get_topic(db, change.topic_id)
        if topic.course_id != course.id:
            raise HTTPException(404, "Proposed topic does not belong to this course.")
        snapshot["topics"] = {str(topic.id): topic.revision}
        if data.kind == "RESOURCE_RECOMMENDATION" and change.resource_id:
            resource = resource_for(db, course, change.resource_id)
            version = latest_version(db, resource.id)
            if version is None:
                raise HTTPException(409, "This resource does not have a usable version.")
            snapshot["resource"] = {"id": resource.id, "version_id": version.id}
    return scopes, snapshot


def lock_snapshot(db: Session, snapshot: dict) -> bool:
    topic_ids = sorted(map(int, snapshot["topics"]))
    if topic_ids:
        db.execute(select(CourseTopic.id).where(CourseTopic.id.in_(topic_ids))
                   .order_by(CourseTopic.id).with_for_update(key_share=True)).all()
    if edge := snapshot.get("edge"):
        db.execute(select(TopicRelationship.id).where(TopicRelationship.id == edge["id"])
                   .with_for_update()).one_or_none()
    if resource := snapshot.get("resource"):
        db.execute(select(LearningResource.id).where(LearningResource.id == resource["id"])
                   .with_for_update()).one_or_none()
    return db.scalar(SNAPSHOT_CHANGED, {"snapshot": json.dumps(snapshot)})


def record_review(db: Session, proposal: KnowledgeProposal, course_id: int, actor: User,
                  decision: str, comment: str):
    db.add(ProposalReview(proposal_id=proposal.id, course_id=course_id, reviewer_id=actor.id,
                          decision=decision, comment=comment))
    audit(db, course_id, actor.id, "PROPOSAL_REVIEWED", "proposal", proposal.id, decision=decision)
    db.flush()


def visible_to(actor: User):
    taught_scope = (
        select(ProposalScope.proposal_id).join(CourseMembership, CourseMembership.course_id == ProposalScope.course_id)
        .where(CourseMembership.user_id == actor.id, CourseMembership.role == CourseRole.TEACHER)
    )
    return or_(KnowledgeProposal.proposer_id == actor.id, KnowledgeProposal.id.in_(taught_scope))


def describe_proposal(db: Session, proposal: KnowledgeProposal) -> dict:
    reviewer = aliased(User)
    scopes = db.execute(select(
        Course.code.label("course_code"), ProposalReview.decision, ProposalReview.comment,
        ProposalReview.created_at.label("reviewed_at"), reviewer.display_name.label("reviewer"),
    ).select_from(ProposalScope).join(Course, Course.id == ProposalScope.course_id)
        .outerjoin(ProposalReview, (ProposalReview.proposal_id == ProposalScope.proposal_id) &
                   (ProposalReview.course_id == ProposalScope.course_id))
        .outerjoin(reviewer, reviewer.id == ProposalReview.reviewer_id)
        .where(ProposalScope.proposal_id == proposal.id).order_by(Course.code))
    affected = db.execute(select(CourseTopic.id, CourseTopic.title, CourseTopic.slug, Course.code.label("course_code"))
                          .join(Course, Course.id == CourseTopic.course_id)
                          .where(CourseTopic.id.in_(list(map(int, proposal.snapshot["topics"])))))
    return {
        "id": proposal.id, "origin_course": db.get(Course, proposal.origin_course_id).code,
        "kind": proposal.kind, "status": proposal.status, "change": proposal.payload,
        "rationale": proposal.rationale, "created_at": proposal.created_at,
        "proposer": db.get(User, proposal.proposer_id).display_name,
        "approvals": [dict(row) for row in scopes.mappings()],
        "affected_topics": [dict(row) for row in affected.mappings()],
        "outcome": proposal.outcome, "outcome_reason": proposal.outcome_reason,
    }


def publish(db: Session, proposal: KnowledgeProposal, actor: User) -> dict:
    change = proposal.payload
    course = db.get(Course, proposal.origin_course_id)
    if proposal.kind in {"CREATE_TOPIC", "UPDATE_TOPIC"}:
        topic_actor(db, actor.id, proposal.id)
        if proposal.kind == "CREATE_TOPIC":
            topic = CourseTopic(course_id=course.id, **change)
            db.add(topic)
        else:
            topic = get_topic(db, change["topic_id"])
            for field in ("title", "definition", "description"):
                if change.get(field) is not None:
                    setattr(topic, field, change[field])
        db.flush()
        db.refresh(topic)
        return {"kind": "topic", "course_code": course.code, "topic_slug": topic.slug,
                "topic_id": topic.id, "version": topic.revision}

    if proposal.kind in RELATIONSHIPS:
        fields = RelationshipWrite.model_validate({key: value for key, value in change.items()
                                                   if key != "relationship_id"})
        edge = (TopicRelationship(origin_proposal_id=proposal.id) if proposal.kind == "CREATE_RELATIONSHIP"
                else db.get(TopicRelationship, change["relationship_id"]))
        before = GraphEdge.model_validate(edge).model_dump(mode="json") if edge.id else None
        result = store_edge(db, edge, fields)
        return {"kind": "relationship", "course_code": course.code, "relationship_id": result.id,
                "before": before, "after": result.model_dump(mode="json")}

    topic = get_topic(db, change["topic_id"])
    data = RecommendResource.model_validate({key: value for key, value in change.items() if key != "topic_id"})
    recommendation = recommend(db, course, topic, actor, data, proposal.id)
    return {"kind": "resource", "course_code": course.code, "topic_slug": topic.slug,
            "association_id": recommendation.id, "version_id": recommendation.recommended_version_id}


@router.post("/courses/{code}/proposals", status_code=201)
def submit_proposal(code: str, data: ProposalCreate, actor: Actor, db: DbSession):
    with commit_changes(db):
        course = require_course(db, code)
        role = require_member(db, actor, course)
        scopes, snapshot = prepare_snapshot(db, course, data)
        proposal = KnowledgeProposal(
            origin_course_id=course.id, proposer_id=actor.id, kind=data.kind, rationale=data.rationale,
            payload=data.change.model_dump(mode="json", exclude_none=True), snapshot=snapshot,
        )
        db.add(proposal)
        db.flush()
        for scope in sorted(scopes):
            db.add(ProposalScope(proposal_id=proposal.id, course_id=scope))
            audit(db, scope, actor.id, "PROPOSAL_SUBMITTED", "proposal", proposal.id, kind=data.kind)
        db.flush()
        if len(scopes) == 2 and role == CourseRole.TEACHER:
            record_review(db, proposal, course.id, actor, "APPROVED", data.rationale)
            proposal.status = "PARTIALLY_APPROVED"
        return describe_proposal(db, proposal)


@router.get("/proposals")
def list_proposals(actor: Actor, db: DbSession, mine: bool = False):
    policy = KnowledgeProposal.proposer_id == actor.id if mine else visible_to(actor)
    proposals = db.scalars(select(KnowledgeProposal).where(policy)
                           .order_by(KnowledgeProposal.id.desc()).limit(100))
    return [describe_proposal(db, proposal) for proposal in proposals]


@router.get("/proposals/{proposal_id}")
def proposal_detail(proposal_id: Id, actor: Actor, db: DbSession):
    proposal = db.scalar(select(KnowledgeProposal).where(KnowledgeProposal.id == proposal_id, visible_to(actor)))
    if proposal is None:
        raise HTTPException(404, "Proposal not found.")
    return describe_proposal(db, proposal)


@router.post("/proposals/{proposal_id}/reviews/{code}")
def review_proposal(proposal_id: Id, code: str, data: ReviewInput, actor: Actor, db: DbSession):
    with commit_changes(db):
        course = require_course(db, code)
        require_teacher(db, actor, course)
        proposal = db.get(KnowledgeProposal, proposal_id, with_for_update=True)
        if proposal is None or db.get(ProposalScope, (proposal_id, course.id)) is None:
            raise HTTPException(404, "Proposal does not require this course's approval.")
        existing = db.get(ProposalReview, (proposal_id, course.id))
        if existing:
            if existing.decision != data.decision:
                raise HTTPException(409, "This course has already made a different decision.")
            return describe_proposal(db, proposal)
        if proposal.status not in OPEN_STATES:
            raise HTTPException(409, f"This proposal is already {proposal.status.lower()}.")

        if data.decision == "REJECTED":
            record_review(db, proposal, course.id, actor, data.decision, data.comment)
            proposal.status = "REJECTED"
            proposal.outcome_reason = data.comment
        elif lock_snapshot(db, proposal.snapshot):
            proposal.status = "STALE"
            proposal.outcome_reason = "Official content changed after submission. Submit a new proposal using current content."
            audit(db, course.id, actor.id, "PROPOSAL_STALE", "proposal", proposal.id)
        else:
            record_review(db, proposal, course.id, actor, data.decision, data.comment)
            if db.scalar(APPROVALS_COMPLETE, {"proposal_id": proposal.id}):
                outcome = publish(db, proposal, actor)
                proposal.outcome = outcome
                proposal.status = "APPROVED"
                decisions = db.execute(select(
                    ProposalReview.course_id, Course.code, ProposalReview.reviewer_id, ProposalReview.created_at,
                ).join(Course, Course.id == ProposalReview.course_id)
                  .where(ProposalReview.proposal_id == proposal.id).order_by(Course.code)).all()
                approvals = [{"course": code, "reviewer_id": reviewer, "reviewed_at": when.isoformat()}
                             for _, code, reviewer, when in decisions]
                for scope, _, _, _ in decisions:
                    audit(db, scope, actor.id, "PROPOSAL_PUBLISHED", "proposal", proposal.id,
                          **outcome, approvals=approvals)
            else:
                proposal.status = "PARTIALLY_APPROVED"
        return describe_proposal(db, proposal)
