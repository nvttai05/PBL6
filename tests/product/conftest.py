import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest
from fastapi.testclient import TestClient
from product.backend.config import Settings
from product.backend.database import migrate
from product.backend.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(database_path=tmp_path / "db.sqlite3", frontend_path=tmp_path / "frontend",
                    log_path=tmp_path / "api.log", data_root=tmp_path / 'data', backup_root=tmp_path / 'backups')


@pytest.fixture
def client(settings):
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as value:
        yield value


def signup(client, username="sampleuser"):
    response = client.post("/api/v1/auth/register", json={"username": username,
        "display_name": "Test User", "password": "test-password-123"})
    assert response.status_code == 201, response.text
    return response.json()


def login(client, username="sampleuser", password="test-password-123"):
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.json()["csrf_token"]}
