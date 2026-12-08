"""Interface abstraite et utilitaires réseau pour les fournisseurs LLM."""

from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class LLMError(Exception):
    """Erreur générique liée à un appel LLM."""


class LLMConfigError(LLMError):
    """Configuration invalide ou clé API manquante pour le fournisseur LLM."""


class LLMNetworkError(LLMError):
    """Erreur réseau ou HTTP lors de l'appel à l'API LLM."""


class LLMRateLimitError(LLMError):
    """Quota ou limite de débit (HTTP 429) atteinte sur l'API LLM."""


class LLMResponseFormatError(LLMError):
    """Réponse LLM vide ou non conforme au format JSON attendu."""


def parse_json_response(raw_text: str) -> dict[str, Any]:
    """Extrait et parse un objet JSON depuis la réponse brute d'un LLM."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = _CODE_FENCE_RE.sub("", cleaned).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        # Tentative d'extraction du premier bloc {...} si du texte entoure le JSON
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise LLMResponseFormatError(
                f"Impossible d'extraire un JSON valide depuis la réponse LLM : {raw_text[:200]}"
            )
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMResponseFormatError(
                f"JSON malformé retourné par le LLM : {exc}"
            ) from exc

    if not isinstance(parsed, dict):
        raise LLMResponseFormatError("La réponse JSON du LLM doit être un objet (dict).")
    return parsed


class BaseLLMProvider(ABC):
    """Interface abstraite commune à tous les fournisseurs LLM (Gemini, OpenAI, Anthropic, Ollama)."""

    provider_name: str = "base"
    _RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})

    def __init__(
        self,
        *,
        model: str,
        timeout: float = 60.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        if not model or not model.strip():
            raise LLMConfigError(f"[{self.provider_name}] Le nom du modèle ne peut pas être vide.")
        self.model = model.strip()
        self.timeout = timeout
        self.max_retries = max(1, max_retries)
        self.backoff_factor = backoff_factor
        self._external_client = client

    @abstractmethod
    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        """Génère une réponse textuelle à partir d'un prompt utilisateur."""

    def generate_json(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        """Génère une réponse structurée et la parse en dictionnaire JSON."""
        raw = self.generate(
            prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            json_mode=True,
        )
        return parse_json_response(raw)

    def _post_json(
        self,
        url: str,
        *,
        payload: dict[str, Any],
        headers: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        """Exécute un POST JSON avec gestion des retries, erreurs réseau et HTTP 429."""
        merged_headers = {"Content-Type": "application/json"}
        if headers:
            merged_headers.update(headers)

        last_error: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 1):
            try:
                if self._external_client is not None:
                    response = self._external_client.post(
                        url, json=payload, headers=merged_headers, timeout=self.timeout
                    )
                else:
                    with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                        response = client.post(url, json=payload, headers=merged_headers)

                if response.status_code == 429:
                    last_error = LLMRateLimitError(
                        f"[{self.provider_name}] Quota API dépassé (HTTP 429)."
                    )
                    if attempt < self.max_retries:
                        self._sleep_before_retry(attempt, response.headers.get("Retry-After"))
                        continue
                    raise last_error

                if response.status_code in self._RETRYABLE_STATUS_CODES:
                    last_error = LLMNetworkError(
                        f"[{self.provider_name}] Erreur temporaire HTTP {response.status_code}."
                    )
                    if attempt < self.max_retries:
                        self._sleep_before_retry(attempt)
                        continue
                    raise last_error

                response.raise_for_status()
                try:
                    return response.json()
                except ValueError as exc:
                    raise LLMResponseFormatError(
                        f"[{self.provider_name}] Réponse HTTP non-JSON : {exc}"
                    ) from exc

            except (LLMRateLimitError, LLMNetworkError, LLMResponseFormatError):
                raise
            except httpx.HTTPStatusError as exc:
                detail = exc.response.text[:300]
                raise LLMNetworkError(
                    f"[{self.provider_name}] Erreur HTTP {exc.response.status_code} : {detail}"
                ) from exc
            except httpx.RequestError as exc:
                last_error = LLMNetworkError(
                    f"[{self.provider_name}] Erreur réseau vers {url} : {exc}"
                )
                if attempt < self.max_retries:
                    logger.warning(
                        "[%s] Tentative %d/%d échouée (%s), nouvel essai...",
                        self.provider_name,
                        attempt,
                        self.max_retries,
                        exc,
                    )
                    self._sleep_before_retry(attempt)
                    continue
                raise last_error from exc

        raise last_error or LLMNetworkError(f"[{self.provider_name}] Échec inconnu.")

    def _sleep_before_retry(
        self, attempt: int, retry_after_header: Optional[str] = None
    ) -> None:
        """Applique un délai exponentiel entre deux tentatives."""
        if self.backoff_factor <= 0:
            return
        delay = self.backoff_factor * (2 ** (attempt - 1))
        if retry_after_header and retry_after_header.isdigit():
            delay = min(float(retry_after_header), 30.0)
        time.sleep(delay)
