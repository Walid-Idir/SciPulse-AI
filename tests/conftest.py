"""Fixtures partagées pour la suite de tests pytest."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.models.cluster_repository import ClusterRepository
from app.models.database import create_db_engine, create_session_factory, init_db
from app.models.repository import ArticleRepository
from app.models.summary_repository import SummaryRepository


@pytest.fixture()
def session_factory() -> sessionmaker[Session]:
    """Retourne une fabrique de sessions connectée à une base SQLite en mémoire."""
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    return create_session_factory(engine)


@pytest.fixture()
def repository(session_factory: sessionmaker[Session]) -> ArticleRepository:
    """Retourne un `ArticleRepository` sur la BDD en mémoire."""
    return ArticleRepository(session_factory)


@pytest.fixture()
def summary_repository(session_factory: sessionmaker[Session]) -> SummaryRepository:
    """Retourne un `SummaryRepository` sur la même BDD en mémoire."""
    return SummaryRepository(session_factory)


@pytest.fixture()
def cluster_repository(session_factory: sessionmaker[Session]) -> ClusterRepository:
    """Retourne un `ClusterRepository` sur la même BDD en mémoire."""
    return ClusterRepository(session_factory)
