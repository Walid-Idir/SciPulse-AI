"""Couche d'accès SQLite pour la gestion des utilisateurs (Authentification JWT)."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.database import UserDB
from app.models.schemas import UserPublic


class UserRepository:
    """CRUD minimal pour les comptes utilisateurs stockés dans SQLite."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def to_public(row: UserDB) -> UserPublic:
        return UserPublic(
            id=row.id,
            email=row.email,
            full_name=row.full_name,
            role=row.role,
        )

    def get_by_email(self, email: str) -> Optional[UserDB]:
        """Recherche un utilisateur par son adresse e-mail normalisée."""
        normalized = email.strip().lower()
        with self._session_factory() as session:
            stmt = select(UserDB).where(UserDB.email == normalized).limit(1)
            return session.execute(stmt).scalar_one_or_none()

    def get_by_id(self, user_id: int) -> Optional[UserDB]:
        """Recherche un utilisateur par son identifiant entier."""
        with self._session_factory() as session:
            return session.get(UserDB, user_id)

    def create_user(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
        role: str = "researcher",
    ) -> UserPublic:
        """Insère un nouvel utilisateur et retourne son profil public."""
        with self._session_factory() as session:
            row = UserDB(
                email=email.strip().lower(),
                full_name=full_name.strip(),
                password_hash=password_hash,
                role=role,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return self.to_public(row)

    def count(self) -> int:
        with self._session_factory() as session:
            stmt = select(func.count(UserDB.id))
            return int(session.execute(stmt).scalar_one())
