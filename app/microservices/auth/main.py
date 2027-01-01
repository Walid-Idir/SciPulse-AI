"""Microservice Auth — Authentification dédiée (bcrypt + JWT HS256).

Isolé sur le port 8003 derrière Traefik (`PathPrefix('/api/auth') || PathPrefix('/auth')`),
avec sa propre base SQLite (`data/auth.db`, pattern Database-per-Service) et ses métriques
Prometheus (`/metrics`).

Lancement local :
    uvicorn app.microservices.auth.main:app --host 0.0.0.0 --port 8003
"""

from __future__ import annotations

import socket
from typing import Callable, Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import Settings
from app.models import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UserPublic,
    UserRepository,
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.services.auth import (
    AuthError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services.metrics import record_auth_event, setup_prometheus_metrics


class VerifyTokenPayload(BaseModel):
    """Requête interne de vérification d'un jeton Bearer JWT."""

    token: str


class VerifyTokenResponse(BaseModel):
    """Réponse interne confirmant la validité d'un jeton JWT."""

    valid: bool
    user: UserPublic
    served_by: str


def _get_settings() -> Settings:
    return Settings()


def _resolve_instance_name(settings: Settings) -> str:
    return settings.instance_name.strip() or f"auth-{socket.gethostname()}"


def create_auth_app(
    *,
    settings_provider: Callable[[], Settings] = _get_settings,
) -> FastAPI:
    """Crée l'application FastAPI du microservice dédié `auth`."""
    application = FastAPI(
        title="SciPulse — Microservice Auth (JWT)",
        version="1.0.0",
        description=(
            "Microservice dédié à la gestion des utilisateurs (bcrypt), à l'émission "
            "et à la vérification des jetons Bearer JWT."
        ),
    )
    setup_prometheus_metrics(application, service_name="auth")

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:8080",
            "http://127.0.0.1:8080",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    initial_settings = settings_provider()
    initial_settings.ensure_data_dirs()
    engine = create_db_engine(initial_settings.auth_database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    user_repo = UserRepository(session_factory)
    bearer_scheme = HTTPBearer(auto_error=False)

    @application.middleware("http")
    async def attach_instance_header(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers["X-Service-Instance"] = _resolve_instance_name(settings_provider())
        return response

    def _verify_and_load_user(token: str, settings: Settings) -> UserPublic:
        try:
            payload = decode_access_token(token, settings)
            user_id = int(payload["sub"])
        except (AuthError, ValueError) as exc:
            record_auth_event("verify", "error")
            raise HTTPException(
                status_code=401,
                detail=str(exc),
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        user_row = user_repo.get_by_id(user_id)
        if user_row is None:
            record_auth_event("verify", "error")
            raise HTTPException(
                status_code=401,
                detail="Utilisateur introuvable ou compte supprimé.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        record_auth_event("verify", "ok")
        return user_repo.to_public(user_row)

    @application.get("/health")
    @application.get("/auth/health")
    def health(settings: Settings = Depends(settings_provider)) -> dict[str, object]:
        return {
            "status": "ok",
            "service": "auth",
            "instance": _resolve_instance_name(settings),
            "algorithm": settings.jwt_algorithm,
            "users_count": user_repo.count(),
        }

    @application.post("/api/auth/register", response_model=AuthResponse, status_code=201)
    @application.post("/internal/register", response_model=AuthResponse, status_code=201)
    def register(
        payload: RegisterRequest,
        settings: Settings = Depends(settings_provider),
    ) -> AuthResponse:
        """Inscrit un nouveau compte (bcrypt) et retourne un jeton Bearer JWT."""
        if user_repo.get_by_email(payload.email) is not None:
            record_auth_event("register", "error")
            raise HTTPException(
                status_code=409,
                detail="Un compte existe déjà avec cette adresse e-mail.",
            )
        role = "admin" if user_repo.count() == 0 else "researcher"
        user = user_repo.create_user(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            role=role,
        )
        token, expires_in = create_access_token(user, settings)
        record_auth_event("register", "ok")
        return AuthResponse(access_token=token, expires_in=expires_in, user=user)

    @application.post("/api/auth/login", response_model=AuthResponse)
    @application.post("/internal/login", response_model=AuthResponse)
    def login(
        payload: LoginRequest,
        settings: Settings = Depends(settings_provider),
    ) -> AuthResponse:
        """Authentifie un utilisateur existant et émet un nouveau jeton Bearer JWT."""
        user_row = user_repo.get_by_email(payload.email)
        if user_row is None or not verify_password(payload.password, user_row.password_hash):
            record_auth_event("login", "error")
            raise HTTPException(
                status_code=401,
                detail="Adresse e-mail ou mot de passe incorrect.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = user_repo.to_public(user_row)
        token, expires_in = create_access_token(user, settings)
        record_auth_event("login", "ok")
        return AuthResponse(access_token=token, expires_in=expires_in, user=user)

    @application.get("/api/auth/me", response_model=UserPublic)
    def get_me(
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
        settings: Settings = Depends(settings_provider),
    ) -> UserPublic:
        """Retourne le profil de l'utilisateur authentifié via son jeton Bearer."""
        if credentials is None or not credentials.credentials:
            record_auth_event("verify", "error")
            raise HTTPException(
                status_code=401,
                detail="Authentification requise : jeton Bearer manquant.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return _verify_and_load_user(credentials.credentials, settings)

    @application.post("/internal/verify", response_model=VerifyTokenResponse)
    def verify_token_endpoint(
        payload: VerifyTokenPayload,
        settings: Settings = Depends(settings_provider),
    ) -> VerifyTokenResponse:
        """Endpoint interne d'introspection permettant à d'autres services de vérifier un JWT."""
        user = _verify_and_load_user(payload.token, settings)
        return VerifyTokenResponse(
            valid=True,
            user=user,
            served_by=_resolve_instance_name(settings),
        )

    return application


app = create_auth_app()
