"""Tests unitaires et d'intégration pour l'authentification JWT + bcrypt."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.microservices.auth.main import create_auth_app
from app.microservices.gestion.main import create_gestion_app
from app.microservices.http_client import ResilientServiceClient
from app.models.schemas import UserPublic
from app.services.auth import (
    AuthError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def _make_auth_client() -> tuple[TestClient, Settings]:
    settings = Settings(
        database_url="sqlite:///:memory:",
        jwt_secret_key="unit-test-secret-key-at-least-32-bytes-long",
        jwt_algorithm="HS256",
        jwt_expire_minutes=60,
    )
    app = create_gestion_app(settings_provider=lambda: settings)
    return TestClient(app), settings


def test_bcrypt_password_hashing_and_verification() -> None:
    hashed = hash_password("MonSuperMotDePasse123!")
    assert hashed != "MonSuperMotDePasse123!"
    assert verify_password("MonSuperMotDePasse123!", hashed) is True
    assert verify_password("MauvaisMotDePasse", hashed) is False


def test_jwt_encode_decode_and_expiration() -> None:
    settings = Settings(
        jwt_secret_key="unit-test-secret-key-at-least-32-bytes-long",
        jwt_algorithm="HS256",
    )
    user = UserPublic(id=42, email="walid@univ.fr", full_name="Walid Idir", role="admin")

    token, expires_in = create_access_token(user, settings, expires_minutes=10)
    assert expires_in == 600
    payload = decode_access_token(token, settings)
    assert payload["sub"] == "42"
    assert payload["email"] == "walid@univ.fr"
    assert payload["role"] == "admin"

    # Jeton expiré -> AuthError
    expired_token, _ = create_access_token(user, settings, expires_minutes=-1)
    with pytest.raises(AuthError):
        decode_access_token(expired_token, settings)

    # Mauvaise clé de signature -> AuthError
    other_settings = Settings(jwt_secret_key="different-secret-key-at-least-32-bytes-long")
    with pytest.raises(AuthError):
        decode_access_token(token, other_settings)


def test_api_routes_require_valid_bearer_jwt() -> None:
    client, _ = _make_auth_client()

    # /api/health reste public
    assert client.get("/api/health").status_code == 200

    # Routes protégées refusées sans JWT
    assert client.get("/api/articles").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/trends").status_code == 401

    # Refus avec faux JWT
    assert (
        client.get("/api/articles", headers={"Authorization": "Bearer faux.token.jwt"}).status_code
        == 401
    )


def test_register_login_duplicate_and_me_flow() -> None:
    client, _ = _make_auth_client()

    # 1. Inscription (1er compte -> role admin)
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "Walid@Univ.fr",
            "full_name": "Walid Idir",
            "password": "password123",
        },
    )
    assert reg.status_code == 201
    reg_body = reg.json()
    assert reg_body["token_type"] == "bearer"
    assert reg_body["user"]["email"] == "walid@univ.fr"
    assert reg_body["user"]["role"] == "admin"
    token = reg_body["access_token"]

    # 2. Doublon e-mail -> HTTP 409
    dup = client.post(
        "/api/auth/register",
        json={
            "email": "walid@univ.fr",
            "full_name": "Autre",
            "password": "password123",
        },
    )
    assert dup.status_code == 409

    # 3. Mauvais mot de passe -> HTTP 401
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "walid@univ.fr", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    # 4. Login valide -> nouveau JWT + accès /api/auth/me et /api/articles
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "walid@univ.fr", "password": "password123"},
    )
    assert ok_login.status_code == 200
    login_token = ok_login.json()["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login_token}"})
    assert me.status_code == 200
    assert me.json()["full_name"] == "Walid Idir"

    articles = client.get("/api/articles", headers={"Authorization": f"Bearer {token}"})
    assert articles.status_code == 200
    assert articles.json()["total_db"] == 0


def test_standalone_auth_microservice_and_stateless_gestion_validation() -> None:
    """Vérifie le microservice `auth` autonome (:8003) et la validation stateless par `gestion`."""
    secret = "shared-microservice-jwt-secret-key-at-least-32-bytes"
    auth_settings = Settings(
        auth_database_url="sqlite:///:memory:",
        jwt_secret_key=secret,
        jwt_algorithm="HS256",
        instance_name="auth-standalone-1",
    )
    auth_app = create_auth_app(settings_provider=lambda: auth_settings)
    auth_client_http = TestClient(auth_app)

    # 1. Health & /metrics sur le microservice `auth`
    health = auth_client_http.get("/auth/health")
    assert health.status_code == 200
    assert health.json()["service"] == "auth"
    assert health.headers["X-Service-Instance"] == "auth-standalone-1"

    # 2. Inscription directement auprès du microservice `auth`
    reg = auth_client_http.post(
        "/api/auth/register",
        json={"email": "service@scipulse.ai", "full_name": "Service User", "password": "password123"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]

    # 3. Introspection /internal/verify sur le microservice `auth`
    verify_resp = auth_client_http.post("/internal/verify", json={"token": token})
    assert verify_resp.status_code == 200
    assert verify_resp.json()["valid"] is True
    assert verify_resp.json()["user"]["email"] == "service@scipulse.ai"

    # 4. `gestion` (avec une base SQLite totalement séparée) accepte le JWT stateless
    gestion_settings = Settings(
        database_url="sqlite:///:memory:",
        jwt_secret_key=secret,
        jwt_algorithm="HS256",
    )
    gestion_app = create_gestion_app(
        settings_provider=lambda: gestion_settings,
        auth_client=ResilientServiceClient(
            service_name="auth",
            base_url="http://auth:8003",
            transport=httpx.ASGITransport(app=auth_app),
        ),
    )
    gestion_client = TestClient(gestion_app)
    res = gestion_client.get("/api/articles", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200

    # 5. Prometheus /metrics exposé par `auth`
    metrics = auth_client_http.get("/metrics")
    assert metrics.status_code == 200
    assert 'service="auth"' in metrics.text
    assert "scipulse_auth_events_total" in metrics.text
