import asyncio
import os
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Path, Request
from pydantic import BaseModel, ValidationError

import telemetry

SERVICE = "stock-api"
STOCK_ROUTE = "/api/stock/{sku}"
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory:8001")
INVENTORY_TIMEOUT = float(os.getenv("INVENTORY_TIMEOUT_SECONDS", "1.0"))

# The SKU becomes part of the internal URL, so only plain characters are accepted.
Sku = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]+$", max_length=32)]


class Stock(BaseModel):
    sku: str
    name: str
    quantity: int


class InventoryUnavailable(Exception):
    def __init__(self, outcome: str):
        super().__init__(outcome)
        self.outcome = outcome


async def call_inventory(client: httpx.AsyncClient, path: str) -> httpx.Response:
    try:
        # HTTPX limits each network operation. This also caps a response that trickles in.
        async with asyncio.timeout(INVENTORY_TIMEOUT * 1.5):
            return await client.get(path, timeout=INVENTORY_TIMEOUT)
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise InventoryUnavailable("timeout") from exc
    except httpx.HTTPError as exc:
        raise InventoryUnavailable("connection_error") from exc


async def fetch_stock(client: httpx.AsyncClient, sku: str) -> Stock | None:
    response = await call_inventory(client, f"/stock/{sku}")
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise InventoryUnavailable("bad_response")
    try:
        return Stock.model_validate_json(response.content)
    except ValidationError as exc:
        raise InventoryUnavailable("bad_response") from exc


def count_call(outcome: str) -> None:
    telemetry.DEPENDENCY_CALLS.labels(SERVICE, "inventory", outcome).inc()


def create_app(transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            base_url=INVENTORY_URL, transport=transport, trust_env=False
        ) as client:
            app.state.inventory = client
            yield

    app = FastAPI(title="Stock API", lifespan=lifespan)

    @app.get(STOCK_ROUTE)
    async def get_stock(sku: Sku, request: Request) -> Stock:
        try:
            stock = await fetch_stock(request.app.state.inventory, sku)
        except InventoryUnavailable as exc:
            count_call(exc.outcome)
            raise HTTPException(
                status_code=503, detail="Stock information is temporarily unavailable"
            ) from exc
        count_call("ok")
        if stock is None:
            raise HTTPException(status_code=404, detail="Unknown SKU")
        return stock

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request):
        try:
            response = await call_inventory(request.app.state.inventory, "/readyz")
            ready = response.status_code == 200
        except InventoryUnavailable:
            ready = False
        if not ready:
            raise HTTPException(status_code=503, detail="Inventory is not ready")
        return {"status": "ready"}

    telemetry.start_series(SERVICE, STOCK_ROUTE, (200, 404, 422, 500, 503))
    for outcome in ("ok", "timeout", "connection_error", "bad_response"):
        telemetry.DEPENDENCY_CALLS.labels(SERVICE, "inventory", outcome)
    telemetry.instrument(app, SERVICE)
    return app


app = create_app()
