import httpx
import pytest
from qdrant_client import AsyncQdrantClient

from app.api.v1.endpoints import health
from app.core.config import Settings
from app.schemas.health import HealthStatus
from app.services.vector import qdrant_service


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("configured_url", "expected_endpoint"),
    [
        (None, "http://legacy-qdrant:6333"),
        ("http://qdrant:6333", "http://qdrant:6333"),
        ("https://vectors.example.test/qdrant/", "https://vectors.example.test/qdrant"),
    ],
)
async def test_qdrant_client_and_readiness_use_configured_endpoint(
    monkeypatch, configured_url, expected_endpoint
):
    """Both Qdrant callers use the configured scheme, port and path."""
    monkeypatch.setenv("QDRANT_HOST", "legacy-qdrant")
    monkeypatch.setenv("QDRANT_PORT", "6333")
    monkeypatch.delenv("QDRANT_API_KEY", raising=False)
    if configured_url is None:
        monkeypatch.delenv("QDRANT_URL", raising=False)
    else:
        monkeypatch.setenv("QDRANT_URL", configured_url)
    requests = []

    def respond(request):
        requests.append(str(request.url))
        if request.url.path.endswith("/readyz"):
            return httpx.Response(200, text="ok")
        return httpx.Response(200, json={"result": {"collections": []}, "status": "ok"})

    transport = httpx.MockTransport(respond)
    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        qdrant_service,
        "AsyncQdrantClient",
        lambda **kwargs: AsyncQdrantClient(
            **kwargs, transport=transport, check_compatibility=False
        ),
    )
    monkeypatch.setattr(
        health.httpx,
        "AsyncClient",
        lambda **kwargs: async_client(**kwargs, transport=transport),
    )
    settings = Settings(_env_file=None)
    service = qdrant_service.QdrantVectorService(settings)
    client = service.get_client()
    try:
        assert (await client.get_collections()).collections == []
        assert (await health.check_qdrant(settings)).status == HealthStatus.HEALTHY
    finally:
        await client.close()

    assert requests == [
        f"{expected_endpoint}/collections",
        f"{expected_endpoint}/readyz",
    ]
