"""Smoke tests for app wiring, the SPA, health, and error envelopes."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "version": "1.0.0",
        "environment": "test",
    }


def test_spa_and_static_assets_are_served(client: TestClient) -> None:
    index = client.get("/")
    assert index.status_code == 200
    assert index.headers["content-type"].startswith("text/html")
    assert "LinkTalk" in index.text
    assert "/static/app.js" in index.text
    assert "no-cache" in index.headers.get("cache-control", "")

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "application/javascript" in script.headers["content-type"] or "text/javascript" in script.headers["content-type"]
    assert "LinkTalk" in script.text

    styles = client.get("/static/styles.css")
    assert styles.status_code == 200
    assert "text/css" in styles.headers["content-type"]

    favicon = client.get("/favicon.ico")
    assert favicon.status_code == 200
    assert "image/svg+xml" in favicon.headers["content-type"]


def test_docs_and_openapi(client: TestClient) -> None:
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()

    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    spec = schema.json()
    assert spec["info"]["title"] == "LinkTalk API"
    paths = spec["paths"]
    assert "/api/v1/auth/register" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/links" in paths
    assert "/api/v1/links/{code}" in paths
    assert "/api/v1/rooms" in paths
    assert "/api/v1/rooms/{room_id}/messages" in paths
    assert "/api/v1/health" in paths
    assert "/{code}" in paths


def test_security_headers_and_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "req-abc-123"})
    assert response.headers["x-request-id"] == "req-abc-123"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"

    generated = client.get("/api/v1/health")
    assert len(generated.headers["x-request-id"]) == 16


def test_cors_headers_for_configured_origins(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "https://app.example.com"})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "*"

    preflight = client.options(
        "/api/v1/links",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "*"


def test_unknown_api_route_uses_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["details"] is None


def test_method_not_allowed_uses_error_envelope(client: TestClient) -> None:
    response = client.put("/api/v1/links")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


def test_protected_route_requires_bearer_token(client: TestClient) -> None:
    response = client.get("/api/v1/links")
    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"
    body = response.json()
    assert body["error"]["code"] == "unauthorized"
    assert "Authentication" in body["error"]["message"]


def test_validation_errors_use_error_envelope_with_details(client: TestClient) -> None:
    response = client.post("/api/v1/auth/register", json={"username": "x"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"] == "Request validation failed."
    details = body["error"]["details"]
    assert isinstance(details, list) and details
    fields = {item["field"] for item in details}
    assert {"username", "email", "password"} <= fields
    for item in details:
        assert set(item) == {"field", "message", "type"}


def test_unknown_short_code_returns_json_404(client: TestClient) -> None:
    response = client.get("/missing-code", follow_redirects=False)
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["error"]["code"] == "link_not_found"
    assert body["error"]["details"] is None
