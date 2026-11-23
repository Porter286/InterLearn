import os
from contextlib import contextmanager
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.db import get_session
from app.auth import hash_password
from app.main import app
from app.models import User
from app.seed import seed_demo


@contextmanager
def database_schema():
    test_url = os.environ.get("TEST_DATABASE_URL")
    if not test_url:
        pytest.fail("Set TEST_DATABASE_URL to a PostgreSQL database where tests may create schemas.")

    engine = create_engine(test_url)
    if engine.dialect.name != "postgresql":
        engine.dispose()
        pytest.fail("Integration tests require PostgreSQL.")

    schema = f"test_interlearn_{uuid4().hex}"
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            connection.execute(text(f'SET search_path TO "{schema}"'))

        config = Config("alembic.ini", attributes={"connection": connection})
        try:
            command.upgrade(config, "head")
            yield connection, config
        finally:
            connection.rollback()
            with connection.begin():
                connection.execute(text("SET search_path TO public"))
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_database():
    with database_schema() as database:
        yield database


@pytest.fixture
def isolated_database():
    with database_schema() as database:
        yield database


@pytest.fixture
def db(migrated_database):
    connection, _ = migrated_database
    with connection.begin() as transaction:
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            seed_demo(session)
            session.commit()
            yield session
        transaction.rollback()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_session] = lambda: db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def account(client, db):
    from secrets import token_urlsafe

    password = token_urlsafe(24)
    configured = set()

    def sign_in(name):
        email = f"{name}@interlearn.example"
        actor = db.scalar(select(User).where(User.email == email))
        if email not in configured:
            actor.demo_password_hash = hash_password(password)
            db.commit()
            configured.add(email)
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return actor
    return sign_in
