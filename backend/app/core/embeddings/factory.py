from functools import lru_cache

from app.core.config import get_settings
from app.core.embeddings.base import EmbeddingProvider
from app.core.embeddings.gemini import GeminiEmbeddingProvider
from app.core.embeddings.mock import DeterministicEmbeddingProvider
from app.core.embeddings.ollama import OllamaEmbeddingProvider

# Gemini-only default model name; stock Ollama servers cannot serve it.
_GEMINI_DEFAULT_EMBEDDING_MODEL = "text-embedding-004"


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    """Factory creating the configured embedding provider."""
    settings = get_settings()
    provider_type = settings.embedding_provider.lower().strip()

    if provider_type in ("mock", "deterministic", "test"):
        return DeterministicEmbeddingProvider(
            dimension=settings.embedding_dimension,
            model_name=settings.embedding_model,
        )

    if provider_type == "ollama":
        model_name = settings.embedding_model.strip()
        if model_name in ("", _GEMINI_DEFAULT_EMBEDDING_MODEL):
            model_name = settings.ollama_embedding_model
        return OllamaEmbeddingProvider(
            base_url=settings.ollama_base_url,
            model_name=model_name,
            dimension=settings.embedding_dimension,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    # If Gemini API key is missing or dummy placeholder, fallback gracefully to deterministic provider
    if not settings.gemini_api_key or settings.gemini_api_key in ("your-gemini-api-key-here", "test-gemini-key"):
        return DeterministicEmbeddingProvider(
            dimension=settings.embedding_dimension,
            model_name=settings.embedding_model,
        )

    return GeminiEmbeddingProvider(
        api_key=settings.gemini_api_key,
        model_name=settings.embedding_model,
        dimension=settings.embedding_dimension,
    )
