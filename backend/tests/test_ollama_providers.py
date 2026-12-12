import asyncio
import json

import httpx
import pytest

from app.core.config import Settings
from app.core.embeddings.factory import get_embedding_provider
from app.core.embeddings.ollama import OllamaEmbeddingProvider
from app.core.errors import LLMResponseError, ProviderTimeoutError, ServiceUnavailableError
from app.core.llm.factory import create_llm_provider
from app.core.llm.ollama import OllamaLLMProvider

# ---------------------------------------------------------------------------
# OllamaLLMProvider
# ---------------------------------------------------------------------------


def _chat_response(content: str) -> httpx.Response:
    return httpx.Response(200, json={"message": {"role": "assistant", "content": content}})


async def test_ollama_llm_posts_chat_payload_and_returns_json():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content)
        return _chat_response(json.dumps({"clauses": []}))

    provider = OllamaLLMProvider(
        base_url="http://localhost:11434/",
        model_name="llama3.1",
        transport=httpx.MockTransport(handler),
        max_retries=0,
    )

    schema = {
        "type": "object",
        "properties": {
            "clauses": {"type": "array"},
            "note": {"type": "string", "nullable": True},
        },
        "required": ["clauses"],
    }
    result = await provider.generate_structured(
        system_instruction="trusted system",
        user_prompt="untrusted user content",
        response_schema=schema,
    )

    assert result == {"clauses": []}
    assert captured["url"] == "http://localhost:11434/api/chat"
    payload = captured["payload"]
    assert payload["model"] == "llama3.1"
    assert payload["stream"] is False
    assert payload["messages"] == [
        {"role": "system", "content": "trusted system"},
        {"role": "user", "content": "untrusted user content"},
    ]
    assert payload["options"]["temperature"] == 0.0
    assert payload["options"]["num_predict"] == 8192
    sent_format = payload["format"]
    assert sent_format["required"] == ["clauses"]
    assert sent_format["properties"]["note"]["type"] == ["string", "null"]
    assert "nullable" not in sent_format["properties"]["note"]


async def test_ollama_llm_uses_json_format_without_schema_and_strips_code_fences():
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["format"] == "json"
        return _chat_response('```json\n{"ok": true}\n```')

    provider = OllamaLLMProvider(transport=httpx.MockTransport(handler), max_retries=0)
    result = await provider.generate_structured(system_instruction="sys", user_prompt="user")
    assert result == {"ok": True}


async def test_ollama_llm_empty_response_raises_llm_response_error():
    provider = OllamaLLMProvider(
        transport=httpx.MockTransport(lambda request: _chat_response("")),
        max_retries=0,
    )
    with pytest.raises(LLMResponseError):
        await provider.generate_structured(system_instruction="sys", user_prompt="user")


async def test_ollama_llm_malformed_json_raises_llm_response_error():
    provider = OllamaLLMProvider(
        transport=httpx.MockTransport(lambda request: _chat_response("not json")),
        max_retries=0,
    )
    with pytest.raises(LLMResponseError):
        await provider.generate_structured(system_instruction="sys", user_prompt="user")


async def test_ollama_llm_timeout_raises_provider_timeout(monkeypatch):
    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("simulated timeout")

    provider = OllamaLLMProvider(transport=httpx.MockTransport(handler), max_retries=1)
    with pytest.raises(ProviderTimeoutError) as exc_info:
        await provider.generate_structured(system_instruction="sys", user_prompt="user")
    assert exc_info.value.code == "LLM_TIMEOUT"


async def test_ollama_llm_http_error_retries_then_service_unavailable(monkeypatch):
    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)

    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(500, text="boom")

    provider = OllamaLLMProvider(transport=httpx.MockTransport(handler), max_retries=1)
    with pytest.raises(ServiceUnavailableError):
        await provider.generate_structured(system_instruction="sys", user_prompt="user")
    assert attempts["count"] == 2


def test_ollama_llm_identity():
    provider = OllamaLLMProvider(model_name="mistral")
    assert provider.provider_name == "ollama"
    assert provider.model_name == "mistral"


# ---------------------------------------------------------------------------
# OllamaEmbeddingProvider
# ---------------------------------------------------------------------------


async def test_ollama_embedding_batch_posts_input_and_returns_vectors():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2], [0.3, 0.4]]})

    provider = OllamaEmbeddingProvider(
        base_url="http://localhost:11434/",
        model_name="nomic-embed-text",
        dimension=2,
        transport=httpx.MockTransport(handler),
    )

    vectors = await provider.embed_batch(["alpha", "beta"])

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert captured["url"] == "http://localhost:11434/api/embed"
    assert captured["payload"] == {"model": "nomic-embed-text", "input": ["alpha", "beta"]}
    assert provider.dimension == 2
    assert provider.model_name == "nomic-embed-text"


async def test_ollama_embedding_text_returns_single_vector():
    provider = OllamaEmbeddingProvider(
        dimension=3,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"embeddings": [[1, 2, 3]]})
        ),
    )
    vector = await provider.embed_text("hello")
    assert vector == [1.0, 2.0, 3.0]


async def test_ollama_embedding_empty_batch_returns_empty_without_request():
    called = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["count"] += 1
        return httpx.Response(200, json={"embeddings": []})

    provider = OllamaEmbeddingProvider(transport=httpx.MockTransport(handler))
    assert await provider.embed_batch([]) == []
    assert called["count"] == 0


async def test_ollama_embedding_vector_count_mismatch_raises():
    provider = OllamaEmbeddingProvider(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"embeddings": [[0.1]]})
        ),
    )
    with pytest.raises(ServiceUnavailableError):
        await provider.embed_batch(["a", "b"])


async def test_ollama_embedding_http_error_raises_service_unavailable():
    provider = OllamaEmbeddingProvider(
        transport=httpx.MockTransport(lambda request: httpx.Response(503, text="down")),
    )
    with pytest.raises(ServiceUnavailableError):
        await provider.embed_text("hello")


async def test_ollama_embedding_timeout_raises_provider_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("simulated timeout")

    provider = OllamaEmbeddingProvider(transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderTimeoutError):
        await provider.embed_text("hello")


# ---------------------------------------------------------------------------
# Factory wiring
# ---------------------------------------------------------------------------


def test_llm_factory_selects_ollama():
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        ollama_base_url="http://ollama.internal:11434",
        embedding_provider="mock",
    )
    provider = create_llm_provider(settings)

    assert isinstance(provider, OllamaLLMProvider)
    assert provider.provider_name == "ollama"
    assert provider.model_name == "llama3.1"
    assert provider._base_url == "http://ollama.internal:11434"


def test_llm_factory_ollama_honors_model_overrides():
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="mistral",
    )
    provider = create_llm_provider(settings)
    assert isinstance(provider, OllamaLLMProvider)
    assert provider.model_name == "mistral"

    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        ollama_llm_model="qwen2.5",
    )
    provider = create_llm_provider(settings)
    assert isinstance(provider, OllamaLLMProvider)
    assert provider.model_name == "qwen2.5"


def test_embedding_factory_selects_ollama(monkeypatch):
    settings = Settings(
        _env_file=None,
        embedding_provider="ollama",
        embedding_dimension=768,
        ollama_base_url="http://ollama.internal:11434",
    )
    monkeypatch.setattr("app.core.embeddings.factory.get_settings", lambda: settings)
    get_embedding_provider.cache_clear()

    provider = get_embedding_provider()

    assert isinstance(provider, OllamaEmbeddingProvider)
    assert provider.model_name == "nomic-embed-text"  # Gemini default swapped for Ollama default
    assert provider.dimension == 768
    get_embedding_provider.cache_clear()


def test_embedding_factory_ollama_honors_embedding_model(monkeypatch):
    settings = Settings(
        _env_file=None,
        embedding_provider="ollama",
        embedding_model="mxbai-embed-large",
    )
    monkeypatch.setattr("app.core.embeddings.factory.get_settings", lambda: settings)
    get_embedding_provider.cache_clear()

    provider = get_embedding_provider()

    assert isinstance(provider, OllamaEmbeddingProvider)
    assert provider.model_name == "mxbai-embed-large"
    get_embedding_provider.cache_clear()
