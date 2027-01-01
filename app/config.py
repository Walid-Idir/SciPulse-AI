"""Configuration centralisée de l'application chargée depuis `.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Paramètres globaux de l'application, lus depuis les variables d'environnement."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Stockage
    database_url: str = "sqlite:///./data/veille.db"
    auth_database_url: str = "sqlite:///./data/auth.db"
    chroma_persist_dir: str = "./data/chroma"

    # LLM (utilisé à partir de la Phase 2)
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    ollama_base_url: str = "http://localhost:11434"

    # Embeddings (Phase 3)
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    # APIs scientifiques
    openalex_email: Optional[str] = None
    semantic_scholar_api_key: Optional[str] = None
    ieee_api_key: Optional[str] = None

    # Réseau
    http_timeout_seconds: float = 30.0
    http_max_retries: int = 3

    # --- Microservices (DNS interne Docker Compose + Circuit Breaker aiobreaker) ---
    instance_name: str = ""
    auth_service_url: str = "http://auth:8003"
    collecte_service_url: str = "http://collecte:8001"
    analyse_service_url: str = "http://analyse:8002"
    inter_service_timeout_seconds: float = 45.0
    circuit_breaker_fail_max: int = 3
    circuit_breaker_reset_seconds: int = 30

    # --- Authentification JWT ---
    jwt_secret_key: str = "change-me-in-env-scipulse-dev-secret-key-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120

    # --- MLflow Tracking ---
    mlflow_enabled: bool = True
    mlflow_tracking_uri: str = "sqlite:///./data/mlflow.db"
    mlflow_artifact_root: str = "./data/mlruns"
    mlflow_experiment_name: str = "SciPulse-AI-Veille"
    mlflow_ui_url: str = "http://localhost:5000"

    def ensure_data_dirs(self) -> None:
        """Crée les répertoires locaux nécessaires pour SQLite et ChromaDB."""
        for db_url in (self.database_url, self.auth_database_url):
            if db_url.startswith("sqlite:///") and db_url != "sqlite:///:memory:":
                db_path = Path(db_url.replace("sqlite:///", "", 1))
                if db_path.parent and str(db_path.parent) not in ("", "."):
                    db_path.parent.mkdir(parents=True, exist_ok=True)
        Path(self.chroma_persist_dir).mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retourne l'instance singleton des paramètres applicatifs."""
    return Settings()
