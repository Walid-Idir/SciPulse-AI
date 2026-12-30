"""Service de suivi d'expériences MLflow Tracking pour le clustering et le RAG prédictif."""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any, Optional

from app.models.schemas import ClusteringResult, TrendReport

logger = logging.getLogger(__name__)


class MLflowTrackerService:
    """Enregistre les paramètres, métriques et artefacts (rapports) dans MLflow Tracking."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        tracking_uri: str = "sqlite:///./data/mlflow.db",
        artifact_root: str = "./data/mlruns",
        experiment_name: str = "SciPulse-AI-Veille",
        ui_url: str = "http://localhost:5000",
    ) -> None:
        self.enabled = enabled
        self.tracking_uri = tracking_uri
        self.artifact_root = artifact_root
        self.experiment_name = experiment_name
        self.ui_url = ui_url

    def _prepare_client(self) -> tuple[Any, str]:
        """Configure MLflow (tracking URI + expérience) et retourne `(mlflow, experiment_id)`."""
        import mlflow

        if self.tracking_uri.startswith("sqlite:///"):
            db_path = Path(self.tracking_uri.replace("sqlite:///", "", 1))
            if db_path.parent and str(db_path.parent) not in ("", "."):
                db_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_dir = Path(self.artifact_root).resolve()
        artifact_dir.mkdir(parents=True, exist_ok=True)

        mlflow.set_tracking_uri(self.tracking_uri)
        existing = mlflow.get_experiment_by_name(self.experiment_name)
        if existing is None:
            exp_id = mlflow.create_experiment(
                name=self.experiment_name,
                artifact_location=artifact_dir.as_uri(),
            )
        else:
            exp_id = existing.experiment_id
        return mlflow, str(exp_id)

    def log_clustering_run(
        self,
        result: ClusteringResult,
        *,
        requested_k: Optional[int],
        silhouette: Optional[float],
        duration_seconds: float,
        llm_provider: str = "",
        llm_model: str = "",
    ) -> Optional[str]:
        """Enregistre une exécution de clustering (Phase 3) dans MLflow."""
        if not self.enabled:
            return None
        try:
            mlflow, exp_id = self._prepare_client()
            run_name = f"clustering-k{len(result.clusters)}"
            with mlflow.start_run(experiment_id=exp_id, run_name=run_name) as run:
                mlflow.set_tags(
                    {
                        "pipeline_stage": "clustering",
                        "llm_provider": llm_provider or "unknown",
                        "llm_model": llm_model or "unknown",
                    }
                )
                mlflow.log_params(
                    {
                        "embedding_model": result.embedding_model,
                        "clustering_method": result.methode_clustering,
                        "requested_k": str(requested_k) if requested_k is not None else "auto",
                        "actual_k": len(result.clusters),
                    }
                )
                metrics: dict[str, float] = {
                    "nb_articles_clusterises": float(result.total_articles_clusterises),
                    "nb_vecteurs_chromadb": float(result.total_vecteurs_indexes),
                    "nb_clusters": float(len(result.clusters)),
                    "duration_seconds": round(float(duration_seconds), 3),
                }
                if silhouette is not None:
                    metrics["silhouette_score"] = round(float(silhouette), 4)
                mlflow.log_metrics(metrics)

                with tempfile.TemporaryDirectory() as tmpdir:
                    clusters_file = Path(tmpdir) / "clusters_summary.json"
                    clusters_file.write_text(
                        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    mlflow.log_artifact(str(clusters_file), artifact_path="clustering")

                return str(run.info.run_id)
        except Exception as exc:
            logger.warning("[MLflow] Échec log_clustering_run (non bloquant) : %s", exc)
            return None

    def log_rag_trends_run(
        self,
        report: TrendReport,
        *,
        top_k: int,
        duration_seconds: float,
        llm_provider: str = "",
    ) -> Optional[str]:
        """Enregistre une exécution RAG prédictif (Phase 4) + le rapport Markdown en artefact."""
        if not self.enabled:
            return None
        try:
            mlflow, exp_id = self._prepare_client()
            run_name = f"rag-trends-{report.domaine[:24]}"
            total_cites = len(report.citations_verifiees) + len(
                report.citations_hors_corpus_filtrees
            )
            valid_rate = (
                round((len(report.citations_verifiees) / total_cites) * 100.0, 2)
                if total_cites > 0
                else 100.0
            )

            with mlflow.start_run(experiment_id=exp_id, run_name=run_name) as run:
                mlflow.set_tags(
                    {
                        "pipeline_stage": "rag_trends",
                        "domaine": report.domaine,
                        "llm_provider": llm_provider or "unknown",
                        "llm_model": report.llm_model or "unknown",
                    }
                )
                mlflow.log_params(
                    {
                        "domaine": report.domaine,
                        "top_k_chromadb": top_k,
                        "llm_model": report.llm_model or "unknown",
                        "niveau_confiance_global": report.niveau_confiance_global,
                    }
                )
                mlflow.log_metrics(
                    {
                        "total_articles": float(report.stats_quantitatives.total_articles),
                        "nb_themes": float(len(report.stats_quantitatives.themes)),
                        "nb_themes_emergents": float(len(report.themes_emergents)),
                        "nb_themes_en_declin": float(len(report.themes_en_declin)),
                        "nb_predictions": float(len(report.predictions)),
                        "citations_verifiees": float(len(report.citations_verifiees)),
                        "citations_hors_corpus_filtrees": float(
                            len(report.citations_hors_corpus_filtrees)
                        ),
                        "taux_citations_valides_pct": valid_rate,
                        "duration_seconds": round(float(duration_seconds), 3),
                    }
                )

                with tempfile.TemporaryDirectory() as tmpdir:
                    md_file = Path(tmpdir) / "rapport_tendances.md"
                    md_file.write_text(report.rapport_markdown or "", encoding="utf-8")
                    mlflow.log_artifact(str(md_file), artifact_path="reports")

                    json_file = Path(tmpdir) / "trend_report.json"
                    json_file.write_text(
                        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    mlflow.log_artifact(str(json_file), artifact_path="reports")

                return str(run.info.run_id)
        except Exception as exc:
            logger.warning("[MLflow] Échec log_rag_trends_run (non bloquant) : %s", exc)
            return None

    def list_recent_runs(self, limit: int = 15) -> dict[str, Any]:
        """Liste les derniers runs MLflow de l'expérience pour l'affichage dans l'UI."""
        base = {
            "enabled": self.enabled,
            "experiment_name": self.experiment_name,
            "tracking_uri": self.tracking_uri,
            "ui_url": self.ui_url,
            "runs": [],
        }
        if not self.enabled:
            return base
        try:
            mlflow, exp_id = self._prepare_client()
            client = mlflow.tracking.MlflowClient(tracking_uri=self.tracking_uri)
            raw_runs = client.search_runs(
                experiment_ids=[exp_id],
                order_by=["attributes.start_time DESC"],
                max_results=limit,
            )
            runs_list: list[dict[str, Any]] = []
            for r in raw_runs:
                runs_list.append(
                    {
                        "run_id": r.info.run_id,
                        "run_name": r.info.run_name or r.info.run_id[:8],
                        "stage": r.data.tags.get("pipeline_stage", "unknown"),
                        "status": r.info.status,
                        "start_time_ms": r.info.start_time,
                        "params": dict(r.data.params),
                        "metrics": dict(r.data.metrics),
                    }
                )
            base["runs"] = runs_list
        except Exception as exc:
            logger.warning("[MLflow] Impossible de lister les runs : %s", exc)
            base["error"] = str(exc)
        return base
