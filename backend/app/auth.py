"""Local demo login and course membership authorization."""

import hashlib
import hmac
import os
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadData, URLSafeTimedSerializer
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Course, CourseMembership, CourseRole, User

router = APIRouter(prefix="/auth", tags=["demo authentication"])
DbSession = Annotated[Session, Depends(get_session)]
COOKIE_NAME = "interlearn_session"
SESSION_SECONDS = 8 * 60 * 60
SECURE_COOKIE = os.getenv("INTERLEARN_SECURE_COOKIE") == "1"
signer = URLSafeTimedSerializer(
    os.getenv("INTERLEARN_SESSION_SECRET") or secrets.token_urlsafe(48),
    salt="interlearn-session-v1",
    signer_kwargs={"digest_method": hashlib.sha256},
)


def password_digest(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000).hex()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{password_digest(password, salt)}"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class DemoSession(BaseModel):
    display_name: str
    email: str
    teacher_courses: list[str]
    member_courses: list[str]


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    expected = os.getenv("INTERLEARN_ORIGIN") or f"{request.url.scheme}://{request.url.netloc}"
    if origin is not None and origin != expected:
        raise HTTPException(403, "This request must come from the InterLearn site.")


def current_user(request: Request, db: DbSession) -> User | None:
    cookie = request.cookies.get(COOKIE_NAME)
    if cookie is None:
        return None
    try:
        user_id = signer.loads(cookie, max_age=SESSION_SECONDS)
    except BadData:
        return None
    user = db.get(User, user_id)
    return user if user and user.demo_password_hash else None


def require_actor(request: Request, user: Annotated[User | None, Depends(current_user)]) -> User:
    check_origin(request)
    if user is None:
        raise HTTPException(401, "Sign in to edit the knowledge network.")
    return user


Actor = Annotated[User, Depends(require_actor)]


def require_teacher(db: Session, user: User, course: Course) -> None:
    role = db.scalar(select(CourseMembership.role).where(
        CourseMembership.user_id == user.id, CourseMembership.course_id == course.id,
    ).with_for_update(read=True))
    if role != CourseRole.TEACHER:
        raise HTTPException(403, "A teacher membership for this course is required.")


def require_member(db: Session, user: User, course: Course) -> str:
    role = db.scalar(select(CourseMembership.role).where(
        CourseMembership.user_id == user.id, CourseMembership.course_id == course.id,
    ).with_for_update(read=True))
    if role is None:
        raise HTTPException(403, "Course membership is required.")
    return role


def describe_session(db: Session, user: User) -> DemoSession:
    memberships = db.execute(select(Course.code, CourseMembership.role).join(CourseMembership).where(
        CourseMembership.user_id == user.id,
    ).order_by(Course.code)).all()
    return DemoSession(display_name=user.display_name, email=user.email,
                       teacher_courses=[code for code, role in memberships if role == CourseRole.TEACHER],
                       member_courses=[code for code, _ in memberships])


@router.get("/session", response_model=DemoSession | None)
def session_status(response: Response, db: DbSession, user: Annotated[User | None, Depends(current_user)]):
    response.headers["Cache-Control"] = "no-store"
    return describe_session(db, user) if user else None


@router.post("/login", response_model=DemoSession)
def login(data: LoginRequest, request: Request, response: Response, db: DbSession):
    check_origin(request)
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    stored = user.demo_password_hash if user else None
    salt, expected = stored.split(":") if stored else ("00" * 16, "00" * 32)
    matches = hmac.compare_digest(password_digest(data.password, bytes.fromhex(salt)), expected)
    if not matches or not stored:
        raise HTTPException(401, "Email or password is incorrect.")
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        COOKIE_NAME, signer.dumps(user.id), max_age=SESSION_SECONDS,
        httponly=True, samesite="strict", secure=SECURE_COOKIE,
    )
    return describe_session(db, user)


@router.post("/logout", status_code=204)
def logout(request: Request):
    check_origin(request)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, httponly=True, samesite="strict", secure=SECURE_COOKIE)
    return response
