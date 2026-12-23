"""Interface commune et helpers réseau pour tous les collecteurs scientifiques."""

from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, Optional

import httpx

from app.models.schemas import Article

logger = logging.getLogger(__name__)


class CollectorError(Exception):
    """Erreur générique levée par un collecteur."""


class CollectorConfigError(CollectorError):
    """Collecteur désactivé ou mal configuré (ex. clé API manquante)."""


class CollectorNetworkError(CollectorError):
    """Erreur réseau ou HTTP empêchant la récupération des articles."""


class CollectorRateLimitError(CollectorError):
    """Quota ou limite de débit (HTTP 429) atteinte sur l'API distante."""


class RateLimiter:
    """Limiteur de débit simple et thread-safe garantissant un intervalle minimal entre requêtes."""

    def __init__(self, min_interval_seconds: float = 0.0) -> None:
        self.min_interval_seconds = max(0.0, float(min_interval_seconds))
        self._lock = threading.Lock()
        self._last_call: float = 0.0

    def wait(self) -> float:
        """Attend si nécessaire pour respecter `min_interval_seconds`. Retourne le temps attendu."""
        if self.min_interval_seconds <= 0:
            return 0.0
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_call
            wait_time = max(0.0, self.min_interval_seconds - elapsed) if self._last_call > 0 else 0.0
            if wait_time > 0:
                time.sleep(wait_time)
            self._last_call = time.monotonic()
            return wait_time


class BaseCollector(ABC):
    """Interface abstraite que doit implémenter chaque source de données."""

    source_name: str = "unknown"
    _RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})

    def __init__(
        self,
        *,
        timeout: float = 30.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        min_request_interval: float = 0.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max(1, max_retries)
        self.backoff_factor = backoff_factor
        self.rate_limiter = RateLimiter(min_request_interval)
        self._external_client = client

    def is_enabled(self) -> bool:
        """Indique si le collecteur est actif et prêt à être interrogé."""
        return True

    @abstractmethod
    def search(
        self,
        query: str,
        year_from: int,
        year_to: int,
        limit: int = 20,
    ) -> list[Article]:
        """Recherche des articles correspondant aux critères donnés."""

    def _validate_search_params(
        self, query: str, year_from: int, year_to: int, limit: int
    ) -> None:
        """Valide les paramètres de recherche communs à tous les collecteurs."""
        if not query or not query.strip():
            raise ValueError("Le paramètre 'query' ne peut pas être vide.")
        if year_from > year_to:
            raise ValueError(
                f"Plage d'années invalide : year_from ({year_from}) > year_to ({year_to})."
            )
        if limit <= 0:
            raise ValueError("Le paramètre 'limit' doit être strictement positif.")

    def _get(
        self,
        url: str,
        *,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> httpx.Response:
        """Exécute une requête HTTP GET avec gestion des retries et du rate limiting."""
        merged_headers = {
            "User-Agent": "VeilleScientifiqueAI/0.1 (https://github.com/veille-scientifique)"
        }
        if headers:
            merged_headers.update(headers)

        last_error: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 1):
            try:
                self.rate_limiter.wait()
                if self._external_client is not None:
                    response = self._external_client.get(
                        url, params=params, headers=merged_headers, timeout=self.timeout
                    )
                else:
                    with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                        response = client.get(url, params=params, headers=merged_headers)

                if response.status_code == 429:
                    last_error = CollectorRateLimitError(
                        f"[{self.source_name}] Quota API dépassé (HTTP 429) sur {url}"
                    )
                    if attempt < self.max_retries:
                        self._sleep_before_retry(attempt, response.headers.get("Retry-After"))
                        continue
                    raise last_error

                if response.status_code in self._RETRYABLE_STATUS_CODES:
                    last_error = CollectorNetworkError(
                        f"[{self.source_name}] Erreur serveur temporaire HTTP {response.status_code}"
                    )
                    if attempt < self.max_retries:
                        self._sleep_before_retry(attempt)
                        continue
                    raise last_error

                response.raise_for_status()
                return response

            except (CollectorRateLimitError, CollectorNetworkError):
                raise
            except httpx.HTTPStatusError as exc:
                raise CollectorNetworkError(
                    f"[{self.source_name}] Erreur HTTP {exc.response.status_code} : {exc}"
                ) from exc
            except httpx.RequestError as exc:
                last_error = CollectorNetworkError(
                    f"[{self.source_name}] Erreur réseau lors de l'appel à {url} : {exc}"
                )
                if attempt < self.max_retries:
                    logger.warning(
                        "[%s] Tentative %d/%d échouée (%s), nouvelle tentative...",
                        self.source_name,
                        attempt,
                        self.max_retries,
                        exc,
                    )
                    self._sleep_before_retry(attempt)
                    continue
                raise last_error from exc

        raise last_error or CollectorNetworkError(f"[{self.source_name}] Échec inconnu sur {url}")

    def _sleep_before_retry(
        self, attempt: int, retry_after_header: Optional[str] = None
    ) -> None:
        """Applique un délai exponentiel avant une nouvelle tentative."""
        if self.backoff_factor <= 0:
            return
        delay = self.backoff_factor * (2 ** (attempt - 1))
        if retry_after_header and retry_after_header.isdigit():
            delay = min(float(retry_after_header), 30.0)
        time.sleep(delay)
