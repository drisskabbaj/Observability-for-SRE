from fastapi import FastAPI, HTTPException

CATALOGUE = {
    "KB-1001": {"name": "Mechanical keyboard", "quantity": 42},
    "MS-2002": {"name": "Wireless mouse", "quantity": 17},
    "MN-3003": {"name": "27-inch monitor", "quantity": 0},
}

app = FastAPI(title="Inventory service")


@app.get("/stock/{sku}")
async def get_stock(sku: str):
    product = CATALOGUE.get(sku)
    if product is None:
        raise HTTPException(status_code=404, detail="Unknown SKU")
    return {"sku": sku, **product}


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    return {"status": "ready"}
