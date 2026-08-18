from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from corpusdelta.db.session import check_database


def test_health_is_liveness_only(client: TestClient) -> None:
    def unexpected_database_call() -> None:
        raise AssertionError("Liveness must not access the database")

    client.app.dependency_overrides[check_database] = unexpected_database_call
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "corpusdelta-api"}


def test_readiness_reports_database_available(client: TestClient) -> None:
    client.app.dependency_overrides[check_database] = lambda: None
    response = client.get("/api/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_readiness_sanitizes_database_failure(client: TestClient) -> None:
    def unavailable() -> None:
        raise OperationalError("SELECT 1", {}, Exception("secret connection detail"))

    client.app.dependency_overrides[check_database] = unavailable
    response = client.get("/api/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable"},
    }
    assert "secret" not in response.text
