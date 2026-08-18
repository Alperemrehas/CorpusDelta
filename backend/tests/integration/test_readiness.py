import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from corpusdelta.core.config import get_settings
from corpusdelta.main import create_app

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_integration_environment() -> None:
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_INTEGRATION_TESTS=1 to run database integration tests")


def test_database_connection_and_vector_extension() -> None:
    engine = create_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT 1")) == 1
            assert connection.scalar(
                text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            )
    finally:
        engine.dispose()


def test_readiness_against_postgres() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}
