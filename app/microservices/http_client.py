"""Client HTTP asynchrone (`httpx.AsyncClient`) protégé par Circuit Breaker (`aiobreaker`).

Ce module centralise la communication inter-services via le DNS interne Docker Compose
(ex. `gestion` -> `http://collecte:8001` et `gestion` -> `http://analyse:8002`).
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Optional

import httpx
from aiobreaker import CircuitBreaker, CircuitBreakerError

logger = logging.getLogger(__name__)


class InterServiceError(Exception):
    """Erreur levée lors d'un échec de communication avec un microservice distant."""


class InterServiceClientError(InterServiceError):
    """Erreur métier HTTP 4xx renvoyée par un microservice (ne déclenche pas le circuit breaker)."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class ServiceCircuitOpenError(InterServiceError):
    """Erreur levée lorsque le circuit breaker est ouvert suite à des échecs répétés."""


class ResilientServiceClient:
    """Client HTTPX asynchrone avec timeout strict et circuit breaker `aiobreaker`."""

    def __init__(
        self,
        *,
        service_name: str,
        base_url: str,
        timeout_seconds: float = 45.0,
        fail_max: int = 3,
        reset_timeout_seconds: int = 30,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.service_name = service_name
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._transport = transport
        self.breaker = CircuitBreaker(
            fail_max=fail_max,
            timeout_duration=timedelta(seconds=reset_timeout_seconds),
            exclude=[InterServiceClientError],
            name=f"breaker-{service_name}",
        )

    @property
    def breaker_state(self) -> str:
        """Retourne l'état courant du circuit breaker (`closed`, `open`, `half-open`)."""
        return str(self.breaker.current_state).lower().replace("circuitbreakerstate.", "")

    @property
    def fail_counter(self) -> int:
        """Retourne le nombre courant d'échecs consécutifs enregistrés."""
        return int(self.breaker.fail_counter)

    async def post_json(
        self,
        path: str,
        payload: dict[str, Any],
    ) -> tuple[dict[str, Any], Optional[str]]:
        """Envoie un POST JSON via `httpx.AsyncClient` protégé par `aiobreaker`.

        Retourne `(donnees_json, instance_id_du_service)`.
        """
        url = f"{self.base_url}{path}"

        async def _do_call() -> tuple[dict[str, Any], Optional[str]]:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=payload)
                if 400 <= response.status_code < 500:
                    detail = response.text[:300]
                    try:
                        body = response.json()
                        if isinstance(body, dict) and "detail" in body:
                            detail = str(body["detail"])
                    except Exception:
                        pass
                    raise InterServiceClientError(response.status_code, detail)
                response.raise_for_status()
                instance_id = response.headers.get("X-Service-Instance")
                return response.json(), instance_id

        try:
            return await self.breaker.call_async(_do_call)
        except InterServiceClientError:
            raise
        except CircuitBreakerError as exc:
            logger.warning(
                "[%s] Circuit breaker OUVERT — appel bloqué vers %s",
                self.service_name,
                url,
            )
            raise ServiceCircuitOpenError(
                f"Circuit breaker ouvert pour le service '{self.service_name}' "
                f"(trop d'échecs récents, réessai automatique bientôt)."
            ) from exc
        except httpx.TimeoutException as exc:
            raise InterServiceError(
                f"Délai d'attente dépassé ({self.timeout_seconds}s) lors de l'appel à '{self.service_name}'."
            ) from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300]
            raise InterServiceError(
                f"Le service '{self.service_name}' a répondu HTTP {exc.response.status_code} : {detail}"
            ) from exc
        except httpx.RequestError as exc:
            raise InterServiceError(
                f"Impossible de joindre le service '{self.service_name}' ({self.base_url}) : {exc}"
            ) from exc

    async def check_health(self, path: str) -> dict[str, Any]:
        """Vérifie l'état de santé d'un microservice sans déclencher le circuit breaker."""
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(3.0),
                transport=self._transport,
            ) as client:
                response = await client.get(url)
                response.raise_for_status()
                data = response.json()
                return {
                    "service": self.service_name,
                    "url": self.base_url,
                    "status": "online",
                    "instance": response.headers.get("X-Service-Instance")
                    or data.get("instance"),
                    "circuit_breaker": self.breaker_state,
                    "fail_counter": self.fail_counter,
                    "details": data,
                }
        except Exception as exc:
            return {
                "service": self.service_name,
                "url": self.base_url,
                "status": "offline",
                "instance": None,
                "circuit_breaker": self.breaker_state,
                "fail_counter": self.fail_counter,
                "error": str(exc),
            }
