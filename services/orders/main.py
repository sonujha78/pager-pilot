import os
from contextlib import asynccontextmanager

import asyncpg
import httpx
from prometheus_client import Gauge
from fastapi import FastAPI, Header, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

INVENTORY = os.environ["INVENTORY_URL"]
PAYMENTS = os.environ["PAYMENTS_URL"]
POOL_IN_USE = Gauge("orders_db_pool_in_use", "DB connections in use")
POOL_MAX = Gauge("orders_db_pool_max", "DB pool size limit")


@asynccontextmanager
async def lifespan(app: FastAPI):
    size = int(os.getenv("DB_POOL_SIZE", "5"))
    app.state.db = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=size)
    db = app.state.db
    POOL_IN_USE.set_function(lambda: db.get_size() - db.get_idle_size())
    POOL_MAX.set_function(db.get_max_size)
    app.state.http = httpx.AsyncClient(timeout=2)
    yield
    await app.state.http.aclose()
    await app.state.db.close()


app = FastAPI(title="orders", lifespan=lifespan)
Instrumentator().instrument(app).expose(app)


class Order(BaseModel):
    customer_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=10)


@app.get("/health")
async def health():
    await app.state.db.fetchval("SELECT 1", timeout=2)
    return {"status": "ok"}


async def finish(order_id: int, status: str):
    await app.state.db.execute("UPDATE orders SET status = $1 WHERE id = $2", status, order_id)
    return {"order_id": order_id, "status": status}


@app.post("/orders")
async def create_order(body: Order, idempotency_key: str = Header(min_length=8)):
    http, db = app.state.http, app.state.db
    found = await http.get(f"{INVENTORY}/products/{body.product_id}")
    if found.status_code == 404:
        raise HTTPException(404, "product not found")
    found.raise_for_status()

    order_id = await db.fetchval(
        "INSERT INTO orders (idempotency_key, customer_id, product_id, quantity) "
        "VALUES ($1, $2, $3, $4) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
        idempotency_key, body.customer_id, body.product_id, body.quantity,
    )
    if order_id is None:
        old = await db.fetchrow(
            "SELECT id, customer_id, product_id, quantity, status FROM orders WHERE idempotency_key = $1",
            idempotency_key,
        )
        if (old["customer_id"], old["product_id"], old["quantity"]) != (
            body.customer_id, body.product_id, body.quantity,
        ):
            raise HTTPException(409, "idempotency key reused with a different order")
        return {"order_id": old["id"], "status": old["status"]}

    item = {"quantity": body.quantity}
    try:
        reserved = await http.post(f"{INVENTORY}/products/{body.product_id}/reserve", json=item)
        if reserved.status_code == 409:
            return await finish(order_id, "out_of_stock")
        reserved.raise_for_status()
    except httpx.HTTPError:
        return await finish(order_id, "reserve_unknown")

    try:
        paid = await http.post(
            f"{PAYMENTS}/charges",
            json={"amount_cents": found.json()["price_cents"] * body.quantity},
            headers={"Idempotency-Key": idempotency_key},
        )
        if 400 <= paid.status_code < 500:
            await http.post(f"{INVENTORY}/products/{body.product_id}/release", json=item)
            return await finish(order_id, "payment_failed")
        paid.raise_for_status()
    except httpx.HTTPError:
        return await finish(order_id, "payment_unknown")

    return await finish(order_id, "confirmed")


@app.get("/customers/{customer_id}/orders")
async def history(customer_id: int):
    rows = await app.state.db.fetch(
        "SELECT id, product_id, quantity, status FROM orders "
        "WHERE customer_id = $1 ORDER BY created_at DESC LIMIT 10",
        customer_id,
    )
    return [dict(r) for r in rows]
