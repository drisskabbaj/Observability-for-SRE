import asyncio
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import api
import inventory


def client_for(handler):
    return TestClient(api.create_app(httpx.MockTransport(handler)))


@pytest.fixture
def connected_api():
    with TestClient(api.create_app(httpx.ASGITransport(app=inventory.app))) as client:
        yield client


def refuse_connection(request):
    raise httpx.ConnectError("connection refused by inventory:8001", request=request)


def test_valid_sku_returns_stock(connected_api):
    response = connected_api.get("/api/stock/KB-1001")
    assert response.status_code == 200
    assert response.json() == {
        "sku": "KB-1001",
        "name": "Mechanical keyboard",
        "quantity": 42,
    }


def test_out_of_stock_product_is_still_a_valid_result(connected_api):
    response = connected_api.get("/api/stock/MN-3003")
    assert response.status_code == 200
    assert response.json()["quantity"] == 0


def test_unknown_sku_returns_404(connected_api):
    response = connected_api.get("/api/stock/NOPE-404")
    assert response.status_code == 404
    assert response.json() == {"detail": "Unknown SKU"}


@pytest.mark.parametrize("sku", ["KB_1001", "KB%201001", "A" * 33])
def test_malformed_sku_never_reaches_inventory(sku):
    calls = []

    def record(request):
        calls.append(request)
        return httpx.Response(200)

    with client_for(record) as client:
        assert client.get(f"/api/stock/{sku}").status_code == 422
    assert calls == []


def test_inventory_down_returns_503_without_internal_details():
    with client_for(refuse_connection) as client:
        response = client.get("/api/stock/KB-1001")
    assert response.status_code == 503
    assert response.json() == {"detail": "Stock information is temporarily unavailable"}


@pytest.mark.parametrize(
    "bad_response",
    [
        httpx.Response(500, text="Traceback: database password"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"sku": "KB-1001"}),
    ],
    ids=["server-error", "invalid-json", "missing-fields"],
)
def test_bad_inventory_response_returns_503(bad_response):
    with client_for(lambda request: bad_response) as client:
        response = client.get("/api/stock/KB-1001")
    assert response.status_code == 503
    assert response.json() == {"detail": "Stock information is temporarily unavailable"}


def test_slow_inventory_is_cut_off(monkeypatch):
    monkeypatch.setattr(api, "INVENTORY_TIMEOUT", 0.05)
    cancelled = []

    async def hang(request):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    with client_for(hang) as client:
        assert client.get("/api/stock/KB-1001").status_code == 503
    assert cancelled == [True]


def test_api_stays_healthy_but_not_ready_when_inventory_is_down():
    with client_for(refuse_connection) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503


def test_api_is_ready_when_inventory_is_up(connected_api):
    assert connected_api.get("/readyz").status_code == 200
