import pytest
from fastapi.testclient import TestClient

from appgenesis.app import create_app


@pytest.mark.parametrize(("production", "expected_status"), [("true", 404), ("false", 200)])
def test_api_documentation_visibility(monkeypatch, production, expected_status):
    monkeypatch.setenv("PRODUCTION", production)

    with TestClient(create_app(), base_url="https://testserver") as client:
        for path in ("/openapi.json", "/docs", "/redoc"):
            assert client.get(path).status_code == expected_status, path
