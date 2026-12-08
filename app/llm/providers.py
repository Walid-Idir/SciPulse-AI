"""Implémentations des fournisseurs LLM : Gemini, OpenAI, Anthropic et Ollama."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from app.llm.base import BaseLLMProvider, LLMConfigError, LLMResponseFormatError


class GeminiProvider(BaseLLMProvider):
    """Fournisseur Google Gemini via l'API REST Generative Language."""

    provider_name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        timeout: float = 60.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise LLMConfigError("[gemini] La variable GEMINI_API_KEY est requise.")
        super().__init__(
            model=model,
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            client=client,
        )
        self._api_key = api_key.strip()

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        url = f"{self.BASE_URL}/{self.model}:generateContent"
        generation_config: dict[str, Any] = {"temperature": temperature}
        if json_mode:
            generation_config["responseMimeType"] = "application/json"

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": generation_config,
        }
        if system_prompt:
            payload["system_instruction"] = {"parts": [{"text": system_prompt}]}

        data = self._post_json(
            url,
            payload=payload,
            headers={"x-goog-api-key": self._api_key},
        )

        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMResponseFormatError("[gemini] Aucun candidat retourné par l'API.")

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
        if not text:
            raise LLMResponseFormatError("[gemini] Réponse textuelle vide.")
        return text


class OpenAIProvider(BaseLLMProvider):
    """Fournisseur OpenAI (API Chat Completions)."""

    provider_name = "openai"
    API_URL = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4o-mini",
        timeout: float = 60.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise LLMConfigError("[openai] La variable OPENAI_API_KEY est requise.")
        super().__init__(
            model=model,
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            client=client,
        )
        self._api_key = api_key.strip()

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        data = self._post_json(
            self.API_URL,
            payload=payload,
            headers={"Authorization": f"Bearer {self._api_key}"},
        )

        choices = data.get("choices") or []
        if not choices:
            raise LLMResponseFormatError("[openai] Aucun choix retourné par l'API.")
        content = ((choices[0].get("message") or {}).get("content") or "").strip()
        if not content:
            raise LLMResponseFormatError("[openai] Réponse textuelle vide.")
        return content


class AnthropicProvider(BaseLLMProvider):
    """Fournisseur Anthropic Claude (API Messages)."""

    provider_name = "anthropic"
    API_URL = "https://api.anthropic.com/v1/messages"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "claude-3-5-haiku-latest",
        max_tokens: int = 2048,
        timeout: float = 60.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise LLMConfigError("[anthropic] La variable ANTHROPIC_API_KEY est requise.")
        super().__init__(
            model=model,
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            client=client,
        )
        self._api_key = api_key.strip()
        self.max_tokens = max_tokens

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_prompt:
            payload["system"] = system_prompt

        data = self._post_json(
            self.API_URL,
            payload=payload,
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": "2023-06-01",
            },
        )

        blocks = data.get("content") or []
        text = "".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        if not text:
            raise LLMResponseFormatError("[anthropic] Réponse textuelle vide.")
        return text


class OllamaProvider(BaseLLMProvider):
    """Fournisseur Ollama local (API /api/chat)."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        model: str = "llama3.1",
        base_url: str = "http://localhost:11434",
        timeout: float = 120.0,
        max_retries: int = 2,
        backoff_factor: float = 1.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        super().__init__(
            model=model,
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            client=client,
        )
        self.base_url = base_url.rstrip("/")

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if json_mode:
            payload["format"] = "json"

        data = self._post_json(f"{self.base_url}/api/chat", payload=payload)
        content = ((data.get("message") or {}).get("content") or "").strip()
        if not content:
            raise LLMResponseFormatError("[ollama] Réponse textuelle vide.")
        return content
