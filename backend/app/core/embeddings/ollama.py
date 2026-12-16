import httpx

from app.core.embeddings.base import EmbeddingProvider
from app.core.errors import ProviderTimeoutError, ServiceUnavailableError
from app.core.logging import get_logger

logger = get_logger("contractguard.embeddings.ollama")


class OllamaEmbeddingProvider(EmbeddingProvider):
    """Local Ollama embedding provider for air-gapped on-premise deployments.

    Text is embedded only by the configured local Ollama server; no contract
    data leaves the local network.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model_name: str = "nomic-embed-text",
        dimension: int = 768,
        timeout_seconds: float = 45.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._dimension = dimension
        self._timeout_seconds = max(1.0, timeout_seconds)
        self._transport = transport

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    async def embed_text(self, text: str) -> list[float]:
        vectors = await self.embed_batch([text])
        if not vectors:
            raise ServiceUnavailableError(
                "No embedding vector returned by Ollama API",
                details={"provider": "ollama", "model": self._model_name},
            )
        return vectors[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        payload = {"model": self._model_name, "input": texts}
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds, transport=self._transport
            ) as client:
                response = await client.post(f"{self._base_url}/api/embed", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"Ollama embedding request exceeded the {self._timeout_seconds:.0f}s timeout.",
                details={"provider": "ollama", "model": self._model_name},
            ) from exc
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                f"Ollama embedding API call failed: {exc}",
                details={"provider": "ollama", "model": self._model_name},
            ) from exc

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ServiceUnavailableError(
                f"Ollama embedding API call failed: {exc}",
                details={"provider": "ollama", "model": self._model_name},
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError(
                f"Ollama embedding API returned malformed JSON: {exc}",
                details={"provider": "ollama", "model": self._model_name},
            ) from exc

        raw_embeddings = data.get("embeddings") if isinstance(data, dict) else None
        if not isinstance(raw_embeddings, list) or len(raw_embeddings) != len(texts):
            raise ServiceUnavailableError(
                "Ollama embedding API returned an unexpected number of vectors.",
                details={
                    "provider": "ollama",
                    "model": self._model_name,
                    "expected": len(texts),
                    "received": len(raw_embeddings) if isinstance(raw_embeddings, list) else None,
                },
            )

        embeddings: list[list[float]] = []
        for vector in raw_embeddings:
            if not isinstance(vector, list):
                raise ServiceUnavailableError(
                    "Ollama embedding API returned a malformed vector.",
                    details={"provider": "ollama", "model": self._model_name},
                )
            try:
                values = [float(value) for value in vector]
            except (TypeError, ValueError) as exc:
                raise ServiceUnavailableError(
                    f"Ollama embedding API returned non-numeric values: {exc}",
                    details={"provider": "ollama", "model": self._model_name},
                ) from exc
            if len(values) != self._dimension:
                logger.warning(
                    "Ollama model %s returned %d dims (configured: %d)",
                    self._model_name,
                    len(values),
                    self._dimension,
                )
            embeddings.append(values)
        return embeddings
