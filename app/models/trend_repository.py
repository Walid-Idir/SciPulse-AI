"""Couche d'accès SQLite pour la persistance des rapports de tendances RAG."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.database import TrendReportDB
from app.models.schemas import TrendReport


class TrendReportRepository:
    """Sauvegarde et récupère les rapports de tendances générés."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def save_report(self, report: TrendReport) -> TrendReport:
        """Enregistre un nouveau rapport de tendances dans SQLite."""
        with self._session_factory() as session:
            session.add(
                TrendReportDB(
                    domaine=report.domaine,
                    payload_json=report.model_dump(mode="json"),
                )
            )
            session.commit()
        return report

    def get_latest(self) -> Optional[TrendReport]:
        """Retourne le dernier rapport généré, ou None s'il n'y en a pas."""
        with self._session_factory() as session:
            stmt = select(TrendReportDB).order_by(TrendReportDB.id.desc()).limit(1)
            row = session.execute(stmt).scalar_one_or_none()
            if row is None:
                return None
            return TrendReport.model_validate(row.payload_json)

    def clear_all(self) -> int:
        """Supprime tous les rapports de tendances enregistrés."""
        with self._session_factory() as session:
            deleted = session.query(TrendReportDB).delete()
            session.commit()
            return int(deleted)
