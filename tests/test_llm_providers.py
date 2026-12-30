"""Tests unitaires pour les fournisseurs LLM (Gemini, OpenAI, Anthropic, Ollama) et la fabrique."""

import json

import httpx
import pytest
import respx

from app.config import Settings
from app.llm.base import (
    LLMConfigError,
    LLMNetworkError,
    LLMRateLimitError,
    LLMResponseFormatError,
    parse_json_response,
)
from app.llm.factory import create_llm_provider
from app.llm.providers import (
    AnthropicProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAIProvider,
)


def test_parse_json_response_handles_markdown_fences() -> None:
    raw = '```json\n{"probleme": "P", "methode": "M"}\n```'
    assert parse_json_response(raw) == {"probleme": "P", "methode": "M"}


def test_parse_json_response_extracts_embedded_object() -> None:
    raw = 'Voici le résultat : {"cle": "valeur"} merci.'
    assert parse_json_response(raw) == {"cle": "valeur"}


def test_parse_json_response_raises_on_invalid_text() -> None:
    with pytest.raises(LLMResponseFormatError):
        parse_json_response("Ceci n'est pas du JSON")


@respx.mock
def test_gemini_provider_generate_json() -> None:
    model = "gemini-3.5-flash-lite"
    url = f"{GeminiProvider.BASE_URL}/{model}:generateContent"
    expected_json = {"probleme": "Latence RAG", "methode": "Index hybride"}

    route = respx.post(url).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(expected_json)}]}}
                ]
            },
        )
    )

    provider = GeminiProvider(api_key="fake-gemini-key", model=model, backoff_factor=0.0)
    result = provider.generate_json("Résume cet article", system_prompt="Tu es chercheur.")

    assert route.called
    request = route.calls[0].request
    assert request.headers["x-goog-api-key"] == "fake-gemini-key"
    body = json.loads(request.content.decode("utf-8"))
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "system_instruction" in body
    assert result == expected_json


@respx.mock
def test_gemini_provider_rate_limit_error() -> None:
    model = "gemini-3.5-flash-lite"
    url = f"{GeminiProvider.BASE_URL}/{model}:generateContent"
    respx.post(url).mock(return_value=httpx.Response(429))

    provider = GeminiProvider(
        api_key="fake-key", model=model, max_retries=2, backoff_factor=0.0
    )
    with pytest.raises(LLMRateLimitError):
        provider.generate("Hello")


@respx.mock
def test_openai_provider_generate() -> None:
    respx.post(OpenAIProvider.API_URL).mock(
        return_value=httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}}]},
        )
    )
    provider = OpenAIProvider(api_key="fake-openai-key", model="gpt-4o-mini", backoff_factor=0.0)
    assert provider.generate_json("Test") == {"ok": True}


@respx.mock
def test_anthropic_provider_generate() -> None:
    respx.post(AnthropicProvider.API_URL).mock(
        return_value=httpx.Response(
            200,
            json={"content": [{"type": "text", "text": '{"ok": true}'}]},
        )
    )
    provider = AnthropicProvider(
        api_key="fake-anthropic-key", model="claude-3-5-haiku-latest", backoff_factor=0.0
    )
    assert provider.generate_json("Test") == {"ok": True}


@respx.mock
def test_ollama_provider_generate() -> None:
    respx.post("http://localhost:11434/api/chat").mock(
        return_value=httpx.Response(
            200,
            json={"message": {"content": '{"ok": true}'}},
        )
    )
    provider = OllamaProvider(model="llama3.1", backoff_factor=0.0)
    assert provider.generate_json("Test") == {"ok": True}


@respx.mock
def test_provider_network_error() -> None:
    model = "gemini-3.5-flash-lite"
    url = f"{GeminiProvider.BASE_URL}/{model}:generateContent"
    respx.post(url).mock(side_effect=httpx.ConnectTimeout("timeout"))

    provider = GeminiProvider(
        api_key="fake-key", model=model, max_retries=2, backoff_factor=0.0
    )
    with pytest.raises(LLMNetworkError):
        provider.generate("Test")


def test_factory_creates_gemini_and_validates_config() -> None:
    settings = Settings(
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key="test-key",
    )
    provider = create_llm_provider(settings)
    assert isinstance(provider, GeminiProvider)
    assert provider.model == "gemini-3.5-flash-lite"

    missing_key_settings = Settings(
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key="",
    )
    with pytest.raises(LLMConfigError):
        create_llm_provider(missing_key_settings)

    bad_provider_settings = Settings(llm_provider="inconnu", llm_model="x")
    with pytest.raises(LLMConfigError):
        create_llm_provider(bad_provider_settings)
