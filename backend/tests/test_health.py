from collections.abc import AsyncIterator

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient

from app import __version__
from app.core.errors import AppError
from app.main import create_app


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()

    # Routes de test pour vérifier le format d'erreur uniforme.
    router = APIRouter(prefix="/api/_test")

    @router.get("/app-error")
    async def app_error() -> None:
        raise AppError("quota_exceeded", "Crédits insuffisants.", status_code=402)

    @router.get("/crash")
    async def crash() -> None:
        raise RuntimeError("boom")

    @router.get("/typed")
    async def typed(n: int) -> int:
        return n

    app.include_router(router)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_health_ok(client: AsyncClient) -> None:
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


async def test_request_id_generated_and_propagated(client: AsyncClient) -> None:
    generated = await client.get("/api/health")
    assert generated.headers["x-request-id"]

    propagated = await client.get("/api/health", headers={"X-Request-ID": "abc-123"})
    assert propagated.headers["x-request-id"] == "abc-123"


async def test_not_found_uses_error_format(client: AsyncClient) -> None:
    response = await client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not Found"}}


async def test_app_error_uses_error_format(client: AsyncClient) -> None:
    response = await client.get("/api/_test/app-error")
    assert response.status_code == 402
    assert response.json() == {
        "error": {"code": "quota_exceeded", "message": "Crédits insuffisants."}
    }


async def test_validation_error_uses_error_format(client: AsyncClient) -> None:
    response = await client.get("/api/_test/typed", params={"n": "abc"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["query", "n"]


async def test_unhandled_error_hides_details(client: AsyncClient) -> None:
    response = await client.get("/api/_test/crash")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Une erreur interne est survenue."}
    }
