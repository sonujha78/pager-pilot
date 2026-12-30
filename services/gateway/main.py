import logging
import os
import uuid
from contextlib import asynccontextmanager

import httpx
from prometheus_fastapi_instrumentator import Instrumentator
from fastapi import FastAPI, Header, HTTPException, Request, Response

INVENTORY = os.environ["INVENTORY_URL"]
ORDERS = os.environ["ORDERS_URL"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=8)
    yield
    await app.state.http.aclose()


app = FastAPI(title="gateway", lifespan=lifespan)
Instrumentator().instrument(app).expose(app)


@app.get("/health")
async def health():
    return {"status": "ok"}


async def forward(method: str, url: str, **kwargs):
    headers = kwargs.pop("headers", {})
    headers["X-Request-ID"] = str(uuid.uuid4())
    try:
        r = await app.state.http.request(method, url, headers=headers, **kwargs)
    except httpx.TimeoutException:
        raise HTTPException(504, "upstream timeout")
    except httpx.HTTPError:
        raise HTTPException(502, "upstream unavailable")
    return Response(r.content, r.status_code, media_type=r.headers.get("content-type"))


@app.get("/api/products/{product_id}")
async def product(product_id: int):
    return await forward("GET", f"{INVENTORY}/products/{product_id}")


@app.post("/api/orders")
async def order(request: Request, idempotency_key: str = Header(min_length=8)):
    if " " in idempotency_key:
        logging.getLogger("uvicorn.error").warning("ValueError: rejected idempotency key: %s", idempotency_key)
        raise HTTPException(400, "invalid idempotency key")
    return await forward(
        "POST",
        f"{ORDERS}/orders",
        content=await request.body(),
        headers={"Content-Type": "application/json", "Idempotency-Key": idempotency_key},
    )


@app.get("/api/customers/{customer_id}/orders")
async def history(customer_id: int):
    return await forward("GET", f"{ORDERS}/customers/{customer_id}/orders")


@app.get("/api/popular")
async def popular():
    return await forward("GET", f"{INVENTORY}/popular")
