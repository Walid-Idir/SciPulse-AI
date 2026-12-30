"""Tests d'intégration des routes FastAPI (`app/api/main.py`)."""

import json
from typing import Optional

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.collectors.base import BaseCollector
from app.config import Settings
from app.llm.base import BaseLLMProvider
from app.models.schemas import Article


class _MockCollector(BaseCollector):
    source_name = "arxiv"

    def search(self, query: str, year_from: int, year_to: int, limit: int = 20) -> list[Article]:
        return [
            Article(
                id="arxiv:2502.99999",
                titre="Next-Gen Scientific Agents",
                auteurs=["Alice Martin", "Bob Dupont"],
                annee=2025,
                source="arxiv",
                abstract="Autonomous LLM agents for literature synthesis.",
                url="https://arxiv.org/abs/2502.99999",
                mots_cles=["cs.AI", "LLM agents"],
            )
        ]


class _MockLLM(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self) -> None:
        super().__init__(model="gemini-3.5-flash-lite", backoff_factor=0.0)
        self.calls = 0

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        self.calls += 1
        return json.dumps(
            {
                "probleme": "Surcharge de publications scientifiques.",
                "methode": "Agents LLM orchestrés pour la synthèse.",
                "resultats": "Gain de temps et précision accrue.",
                "limites": "Corpus limité à arXiv.",
                "mots_cles": ["LLM agents", "synthèse"],
                "contribution_principale": "Pipeline multi-agents pour la veille.",
            }
        )


def _make_client() -> tuple[TestClient, _MockLLM]:
    mock_llm = _MockLLM()
    test_settings = Settings(
        database_url="sqlite:///:memory:",
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key="test-key",
    )
    test_app = create_app(
        settings_provider=lambda: test_settings,
        collectors_factory=lambda _: [_MockCollector(backoff_factor=0.0)],
        llm_factory=lambda _: mock_llm,
    )
    return TestClient(test_app), mock_llm


def test_api_full_flow_collect_list_and_summarize() -> None:
    client, mock_llm = _make_client()

    # 1. Health & Config
    assert client.get("/api/health").json() == {"status": "ok"}
    cfg = client.get("/api/config").json()
    assert cfg["llm_provider"] == "gemini"
    assert cfg["llm_key_configured"] is True

    # 2. Collect
    collect_resp = client.post(
        "/api/collect",
        json={
            "query": "LLM agents",
            "year_from": 2024,
            "year_to": 2026,
            "limit_per_source": 5,
            "sources": ["arxiv"],
        },
    )
    assert collect_resp.status_code == 200
    assert collect_resp.json()["total_inseres"] == 1

    # 3. Summarize single article (1st call LLM, 2nd call cache)
    s1 = client.post("/api/articles/arxiv:2502.99999/summarize", json={"force_refresh": False})
    assert s1.status_code == 200
    assert s1.json()["from_cache"] is False
    assert mock_llm.calls == 1

    s2 = client.post("/api/articles/arxiv:2502.99999/summarize", json={"force_refresh": False})
    assert s2.status_code == 200
    assert s2.json()["from_cache"] is True
    assert mock_llm.calls == 1

    # 4. List articles with attached summary
    listed = client.get("/api/articles").json()
    assert listed["total_db"] == 1
    assert listed["total_summaries"] == 1
    assert listed["items"][0]["summary"]["contribution_principale"] == (
        "Pipeline multi-agents pour la veille."
    )

    # 5. Clear corpus back to 0 articles
    cleared = client.delete("/api/articles")
    assert cleared.status_code == 200
    assert cleared.json() == {"deleted_articles": 1, "deleted_summaries": 1}
    after = client.get("/api/articles").json()
    assert after["total_db"] == 0
    assert after["total_summaries"] == 0
