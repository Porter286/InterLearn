"""Course-private resources, recommendations, and versioned PDF storage."""

import hashlib
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pypdf import PdfReader
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.auth import Actor, DbSession, require_member, require_teacher
from app.collaboration_models import LearningResource, ResourceVersion, TopicResource
from app.collaboration_schemas import ExternalVersion, Id, Rating, RecommendationRationale, RecommendResource, RecommendVersion, Recommendation, Title
from app.knowledge import commit_changes
from app.knowledge_queries import require_course, require_topic
from app.models import Course, CourseTopic, User
from app.provenance import audit

router = APIRouter(prefix="/courses", tags=["resources"])
PDF_LIMIT = 10 * 1024 * 1024
FILE_KEY = re.compile(r"[0-9a-f]{32}\.pdf")
RESOURCE_ROUTE = "/{code}/topics/{slug}/resources"
ASSOCIATION_ROUTE = RESOURCE_ROUTE + "/{association_id}"


def topic_access(db: Session, actor: User, code: str, slug: str, *, teacher: bool = False):
    course = require_course(db, code)
    (require_teacher if teacher else require_member)(db, actor, course)
    return course, require_topic(db, course, slug, reference=True)


def association_for(db: Session, topic: CourseTopic, association_id: int, *, lock=False) -> TopicResource:
    query = select(TopicResource).where(TopicResource.id == association_id, TopicResource.topic_id == topic.id)
    association = db.scalar(query.with_for_update() if lock else query)
    if association is None:
        raise HTTPException(404, "Resource recommendation not found for this topic.")
    return association


def version_for(db: Session, association: TopicResource, version_id: int) -> ResourceVersion:
    version = db.scalar(select(ResourceVersion).where(
        ResourceVersion.id == version_id, ResourceVersion.resource_id == association.resource_id,
    ))
    if version is None:
        raise HTTPException(404, "Resource version not found for this resource.")
    return version


def resource_for(db: Session, course: Course, resource_id: int, *, lock=False) -> LearningResource:
    query = select(LearningResource).where(
        LearningResource.id == resource_id, LearningResource.course_id == course.id,
    )
    resource = db.scalar(query.with_for_update() if lock else query)
    if resource is None:
        raise HTTPException(404, "Resource not found in this course.")
    return resource


LATEST_VERSION = text("""
    SELECT id, version FROM resource_versions
    WHERE resource_id = :resource_id
    ORDER BY version DESC LIMIT 1
""")


def latest_version(db: Session, resource_id: int):
    return db.execute(LATEST_VERSION, {"resource_id": resource_id}).one_or_none()


def next_version(db: Session, resource: LearningResource, actor: User, **fields) -> ResourceVersion:
    latest = latest_version(db, resource.id)
    version = ResourceVersion(resource_id=resource.id, version=latest.version + 1 if latest else 1,
                              creator_id=actor.id, **fields)
    db.add(version)
    db.flush()
    audit(db, resource.course_id, actor.id, "RESOURCE_VERSION_ADDED", "resource", resource.id,
          version_id=version.id, previous_version_id=latest.id if latest else None)
    return version


def add_external_version(db: Session, resource: LearningResource, actor: User, data: ExternalVersion):
    if data.media_type.startswith("video/") and resource.kind != "VIDEO":
        raise HTTPException(422, "Direct playback is only available for video resources.")
    if data.duration_ms is not None and resource.kind != "VIDEO":
        raise HTTPException(422, "Only video resources have a duration.")
    if data.media_type == "application/pdf" and resource.kind != "PDF":
        raise HTTPException(422, "PDF media requires a PDF resource.")
    return next_version(db, resource, actor, source_url=str(data.source_url),
                        media_type=data.media_type, duration_ms=data.duration_ms)


def create_resource(db: Session, course: Course, actor: User, title: str, kind: str) -> LearningResource:
    resource = LearningResource(course_id=course.id, creator_id=actor.id, title=title, kind=kind)
    db.add(resource)
    db.flush()
    audit(db, course.id, actor.id, "RESOURCE_CREATED", "resource", resource.id, kind=kind)
    return resource


def link_resource(db: Session, topic: CourseTopic, actor: User, resource: LearningResource,
                  version_id: int, instruction: Recommendation, proposal_id=None) -> TopicResource:
    link = TopicResource(
        course_id=topic.course_id, topic_id=topic.id, resource_id=resource.id,
        recommended_version_id=version_id, recommender_id=actor.id, proposal_id=proposal_id,
        **instruction.model_dump(include={"rationale", "learning_order", "difficulty"}),
    )
    db.add(link)
    db.flush()
    audit(db, topic.course_id, actor.id, "RESOURCE_RECOMMENDED", "topic_resource", link.id,
          resource_id=resource.id, version_id=version_id, topic_id=topic.id, proposal_id=proposal_id)
    return link


def recommend(db: Session, course: Course, topic: CourseTopic, actor: User,
              data: RecommendResource, proposal_id=None) -> TopicResource:
    if data.external is not None:
        resource = create_resource(db, course, actor, data.external.title, data.external.kind)
        version_id = add_external_version(db, resource, actor, data.external).id
    else:
        resource = resource_for(db, course, data.resource_id, lock=True)
        latest = latest_version(db, resource.id)
        if latest is None:
            raise HTTPException(409, "This resource does not have a usable version.")
        version_id = latest.id
    return link_resource(db, topic, actor, resource, version_id, data, proposal_id)


def describe_version(version: ResourceVersion) -> dict:
    return {
        "id": version.id, "version": version.version, "source_url": version.source_url,
        "media_type": version.media_type, "is_hosted": version.storage_key is not None,
        "created_at": version.created_at, "creator_id": version.creator_id,
        "byte_size": version.byte_size, "page_count": version.page_count,
        "duration_ms": version.duration_ms,
        "sha256": version.sha256.hex() if version.sha256 else None,
    }


def describe_association(db: Session, association: TopicResource, *, details=False) -> dict:
    resource = db.get(LearningResource, association.resource_id)
    output = {
        "id": association.id, "resource_id": resource.id, "title": resource.title,
        "kind": resource.kind, "rationale": association.rationale, "learning_order": association.learning_order,
        "difficulty": association.difficulty, "recommender_id": association.recommender_id,
        "creator_id": resource.creator_id, "proposal_id": association.proposal_id,
        "recommended_version": describe_version(version_for(db, association, association.recommended_version_id)),
    }
    if details:
        output["versions"] = [describe_version(version) for version in db.scalars(
            select(ResourceVersion).where(ResourceVersion.resource_id == resource.id)
            .order_by(ResourceVersion.version.desc())
        )]
    return output


def storage_directory() -> Path:
    default = Path(__file__).resolve().parents[2] / ".local" / "resource-files"
    return Path(os.environ.get("INTERLEARN_FILE_STORAGE", default)).resolve()


def storage_path(key: str) -> Path:
    if not FILE_KEY.fullmatch(key):
        raise HTTPException(404, "Hosted file not found.")
    directory = storage_directory()
    candidate = directory / key
    if candidate.is_symlink() or candidate.resolve().parent != directory:
        raise HTTPException(404, "Hosted file not found.")
    return candidate


def pdf_page_count(source) -> int:
    if source.read(5) != b"%PDF-":
        raise HTTPException(422, "This file does not have a PDF signature.")
    source.seek(0)
    try:
        reader = PdfReader(source, strict=True)
        page_count = 0 if reader.is_encrypted else len(reader.pages)
    except Exception as error:
        raise HTTPException(422, "The PDF could not be read.") from error
    if not 1 <= page_count <= 2000:
        raise HTTPException(422, "Use an unencrypted PDF with between 1 and 2000 pages.")
    return page_count


@contextmanager
def staged_pdf(upload: UploadFile):
    if upload.content_type != "application/pdf":
        raise HTTPException(415, "Upload an application/pdf file.")
    if upload.size is not None and upload.size > PDF_LIMIT:
        raise HTTPException(413, "PDF uploads are limited to 10 MiB.")
    directory = storage_directory()
    directory.mkdir(parents=True, exist_ok=True)
    key = f"{uuid4().hex}.pdf"
    final = storage_path(key)
    temporary = directory / (key + ".tmp")
    size = 0
    checksum = hashlib.sha256()
    renamed = False
    completed = False
    try:
        with temporary.open("xb") as output:
            chunk = upload.file.read(64 * 1024)
            while chunk:
                size += len(chunk)
                if size > PDF_LIMIT:
                    raise HTTPException(413, "PDF uploads are limited to 10 MiB.")
                checksum.update(chunk)
                output.write(chunk)
                chunk = upload.file.read(64 * 1024)
        with temporary.open("rb") as source:
            page_count = pdf_page_count(source)
        temporary.rename(final)
        renamed = True
        yield dict(storage_key=key, byte_size=size, sha256=checksum.digest(),
                   media_type="application/pdf", page_count=page_count)
        completed = True
    except DBAPIError as error:
        # If the connection was lost, preserve the file in case the commit succeeded.
        completed = error.connection_invalidated
        raise
    finally:
        temporary.unlink(missing_ok=True)
        if renamed and not completed:
            final.unlink(missing_ok=True)


@router.get("/{code}/resources")
def course_resources(code: str, actor: Actor, db: DbSession):
    course = require_course(db, code)
    require_member(db, actor, course)
    rows = db.execute(select(LearningResource.id, LearningResource.title, LearningResource.kind)
                      .where(LearningResource.course_id == course.id)
                      .order_by(LearningResource.title))
    return [dict(row) for row in rows.mappings()]


@router.get(RESOURCE_ROUTE)
def topic_resources(code: str, slug: str, actor: Actor, db: DbSession):
    _, topic = topic_access(db, actor, code, slug)
    links = db.scalars(select(TopicResource).where(TopicResource.topic_id == topic.id)
                       .order_by(TopicResource.learning_order, TopicResource.id))
    return [describe_association(db, link) for link in links]


@router.post(RESOURCE_ROUTE, status_code=201)
def recommend_resource(code: str, slug: str, data: RecommendResource, actor: Actor, db: DbSession):
    with commit_changes(db):
        course, topic = topic_access(db, actor, code, slug, teacher=True)
        return describe_association(db, recommend(db, course, topic, actor, data))


@router.post(RESOURCE_ROUTE + "/pdf", status_code=201)
def upload_pdf(code: str, slug: str, actor: Actor, db: DbSession, file: Annotated[UploadFile, File()],
               title: Annotated[Title, Form()],
               rationale: Annotated[RecommendationRationale | None, Form()] = None,
               learning_order: Annotated[Id, Form()] = 1,
               difficulty: Annotated[Rating | None, Form()] = None):
    course, topic = topic_access(db, actor, code, slug, teacher=True)
    with staged_pdf(file) as fields, commit_changes(db):
        resource = create_resource(db, course, actor, title, "PDF")
        version = next_version(db, resource, actor, **fields)
        link = link_resource(db, topic, actor, resource, version.id, Recommendation(
            rationale=rationale, learning_order=learning_order, difficulty=difficulty,
        ))
        return describe_association(db, link)


@router.get(ASSOCIATION_ROUTE)
def resource_detail(code: str, slug: str, association_id: Id, actor: Actor, db: DbSession):
    _, topic = topic_access(db, actor, code, slug)
    return describe_association(db, association_for(db, topic, association_id), details=True)


def recommend_new_version(db: Session, actor: User, link: TopicResource, version: ResourceVersion):
    previous = link.recommended_version_id
    link.recommended_version_id = version.id
    audit(db, link.course_id, actor.id, "RESOURCE_RECOMMENDATION_UPDATED", "topic_resource", link.id,
          previous_version_id=previous, version_id=version.id)


@router.post(ASSOCIATION_ROUTE + "/versions", status_code=201)
def add_version(code: str, slug: str, association_id: Id, data: ExternalVersion, actor: Actor, db: DbSession):
    with commit_changes(db):
        course, topic = topic_access(db, actor, code, slug, teacher=True)
        link = association_for(db, topic, association_id, lock=True)
        resource = resource_for(db, course, link.resource_id, lock=True)
        version = add_external_version(db, resource, actor, data)
        recommend_new_version(db, actor, link, version)
        return describe_version(version)


@router.post(ASSOCIATION_ROUTE + "/versions/pdf", status_code=201)
def add_pdf_version(code: str, slug: str, association_id: Id, actor: Actor, db: DbSession,
                    file: Annotated[UploadFile, File()]):
    course, topic = topic_access(db, actor, code, slug, teacher=True)
    with staged_pdf(file) as fields, commit_changes(db):
        link = association_for(db, topic, association_id, lock=True)
        resource = resource_for(db, course, link.resource_id, lock=True)
        if resource.kind != "PDF":
            raise HTTPException(422, "Only a PDF resource can receive a hosted PDF version.")
        version = next_version(db, resource, actor, **fields)
        recommend_new_version(db, actor, link, version)
        return describe_version(version)


@router.put(ASSOCIATION_ROUTE + "/recommended-version")
def set_recommended_version(code: str, slug: str, association_id: Id, data: RecommendVersion,
                            actor: Actor, db: DbSession):
    with commit_changes(db):
        _, topic = topic_access(db, actor, code, slug, teacher=True)
        link = association_for(db, topic, association_id, lock=True)
        version = version_for(db, link, data.version_id)
        if link.recommended_version_id != version.id:
            recommend_new_version(db, actor, link, version)
        return describe_version(version)


@router.get(ASSOCIATION_ROUTE + "/versions/{version_id}/file")
def download_file(code: str, slug: str, association_id: Id, version_id: Id, actor: Actor, db: DbSession):
    _, topic = topic_access(db, actor, code, slug)
    link = association_for(db, topic, association_id)
    version = version_for(db, link, version_id)
    if version.storage_key is None:
        raise HTTPException(404, "This version is an external resource.")
    path = storage_path(version.storage_key)
    if not path.is_file():
        raise HTTPException(404, "Hosted file not found.")
    return FileResponse(path, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })
