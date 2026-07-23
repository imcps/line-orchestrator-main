"""Shared test fixtures: in-memory SQLite DB and API client."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base, get_db
from app.main import create_app


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    # Both background simulators disabled: HTTP-level tests must never
    # depend on real wall-clock timing or background-generated data.
    # Bay/queue/movement/MES-stream logic gets direct, synchronous
    # service-level tests instead (tests/test_bay_allocation.py,
    # tests/test_simulation.py, tests/test_mes_stream.py).
    app = create_app(enable_simulator=False, enable_mes_stream=False)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
