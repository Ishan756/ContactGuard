import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.embeddings.factory import get_embedding_provider
from app.core.embeddings.mock import DeterministicEmbeddingProvider
from app.core.llm.factory import get_llm_provider
from app.core.llm.mock import MockLLMProvider
from app.db.models import Base
from app.db.session import get_db, get_session_factory
from app.main import app

TEST_REVIEWER_ID = "reviewer-a"
REVIEWER_AUTH_HEADERS = {
    "X-Reviewer-ID": TEST_REVIEWER_ID,
    "X-Workflow-Key": "dev-workflow-review-key",
}
ADMIN_AUTH_HEADERS = {
    "X-Reviewer-ID": "admin-test",
    "X-Workflow-Key": "dev-admin-key-change-in-production",
}

# Shared in-memory SQLite engine for async tests
TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
test_engine = create_async_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = async_sessionmaker(
    test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


@pytest.fixture(autouse=True)
async def setup_test_database():
    """Create all tables before each test and drop them after."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def override_get_db():
    """Dependency override providing isolated in-memory test DB session."""
    async with TestingSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@pytest.fixture
async def db_session():
    """Direct session for arranging validator test data in the shared test database."""
    async with TestingSessionLocal() as session:
        yield session


@pytest.fixture
async def async_client():
    """Async test client using httpx ASGITransport with test database overrides."""
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_session_factory] = lambda: TestingSessionLocal
    app.dependency_overrides[get_embedding_provider] = lambda: DeterministicEmbeddingProvider(dimension=768)
    app.dependency_overrides[get_llm_provider] = lambda: MockLLMProvider(model_name="mock-clause-extractor")
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
async def auth_client(async_client: AsyncClient):
    """Authenticated reviewer client for protected API tests."""
    async_client.headers.update(REVIEWER_AUTH_HEADERS)
    yield async_client
