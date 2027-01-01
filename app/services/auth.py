"""Service d'authentification JWT (PyJWT HS256) et hachage bcrypt des mots de passe."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.config import Settings
from app.models.schemas import UserPublic


class AuthError(Exception):
    """Erreur d'authentification ou de validation de jeton JWT."""


def hash_password(plain_password: str) -> str:
    """Hache un mot de passe en clair avec `bcrypt` (sel aléatoire)."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Vérifie qu'un mot de passe en clair correspond au hash `bcrypt` stocké."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    user: UserPublic,
    settings: Settings,
    *,
    expires_minutes: int | None = None,
) -> tuple[str, int]:
    """Génère un jeton JWT signé (HS256) et retourne `(token, duree_en_secondes)`."""
    minutes = expires_minutes if expires_minutes is not None else settings.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=minutes)

    payload: dict[str, Any] = {
        "sub": str(user.id),
        "email": user.email,
        "name": user.full_name,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return str(token), int(minutes * 60)


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Vérifie la signature et l'expiration d'un JWT et retourne son payload."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Session expirée : jeton JWT expiré.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Jeton JWT invalide.") from exc

    if not payload.get("sub"):
        raise AuthError("Jeton JWT incomplet (claim 'sub' manquant).")
    return dict(payload)
