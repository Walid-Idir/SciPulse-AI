"""Fabrique de fournisseur LLM à partir de la configuration `.env`."""

from __future__ import annotations

from typing import Optional

import httpx

from app.config import Settings
from app.llm.base import BaseLLMProvider, LLMConfigError
from app.llm.providers import (
    AnthropicProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAIProvider,
)


def create_llm_provider(
    settings: Settings,
    *,
    client: Optional[httpx.Client] = None,
) -> BaseLLMProvider:
    """Instancie le fournisseur LLM configuré dans `Settings`."""
    provider = settings.llm_provider.strip().lower()
    common_kwargs = {
        "model": settings.llm_model,
        "timeout": max(settings.http_timeout_seconds, 60.0),
        "max_retries": settings.http_max_retries,
        "client": client,
    }

    if provider in ("gemini", "google"):
        return GeminiProvider(api_key=settings.gemini_api_key or "", **common_kwargs)
    if provider == "openai":
        return OpenAIProvider(api_key=settings.openai_api_key or "", **common_kwargs)
    if provider == "anthropic":
        return AnthropicProvider(api_key=settings.anthropic_api_key or "", **common_kwargs)
    if provider == "ollama":
        return OllamaProvider(base_url=settings.ollama_base_url, **common_kwargs)

    raise LLMConfigError(
        f"Fournisseur LLM non supporté : '{settings.llm_provider}'. "
        "Valeurs attendues : gemini, openai, anthropic, ollama."
    )
