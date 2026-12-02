# Covers root, health and version endpoints. The database probe tests verify both connection status and
# the public error shape.

from app.db.session import get_db
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["health"] == "/health"


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "Smart IT Helpdesk API" in data["service"]


def test_api_v1_endpoint():
    response = client.get("/api/v1")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "operational"


def test_database_health_check_connected():
    class HealthyDatabase:
        def execute(self, _query):
            class Result:
                @staticmethod
                def scalar():
                    return 1
            return Result()

    app.dependency_overrides[get_db] = lambda: HealthyDatabase()
    try:
        response = client.get("/health/db")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json()["status"] == "connected"


# Replace the database dependency with a failing session and assert that the response exposes a generic
# failure.
def test_database_health_check_hides_exception_details():
    def failed_database():
        class FailedDatabase:
            @staticmethod
            def execute(_query):
                raise RuntimeError("private database host and credentials")

        yield FailedDatabase()

    app.dependency_overrides[get_db] = failed_database
    try:
        response = client.get("/health/db")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.json()["detail"] == {
        "status": "disconnected",
        "database": "PostgreSQL",
    }
    assert "private database" not in response.text
