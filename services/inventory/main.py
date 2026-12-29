import json
import os
from contextlib import asynccontextmanager

import asyncpg
import redis.asyncio as redis
from fastapi import FastAPI, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

CACHE_TTL = 30


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=5)
    app.state.cache = redis.from_url(os.environ["REDIS_URL"], socket_timeout=1)
    yield
    await app.state.cache.aclose()
    await app.state.db.close()


app = FastAPI(title="inventory", lifespan=lifespan)
Instrumentator().instrument(app).expose(app)


class Reservation(BaseModel):
    quantity: int = Field(gt=0)


@app.get("/health")
async def health():
    await app.state.db.fetchval("SELECT 1")
    await app.state.cache.ping()
    return {"status": "ok"}


@app.get("/products/{product_id}")
async def get_product(product_id: int):
    key = f"product:{product_id}"
    cached = await app.state.cache.get(key)
    if cached:
        return json.loads(cached)
    row = await app.state.db.fetchrow(
        "SELECT id, name, price_cents, stock FROM products WHERE id = $1", product_id
    )
    if row is None:
        raise HTTPException(404, "product not found")
    product = dict(row)
    await app.state.cache.set(key, json.dumps(product), ex=CACHE_TTL)
    return product


@app.post("/products/{product_id}/reserve")
async def reserve(product_id: int, body: Reservation):
    stock = await app.state.db.fetchval(
        "UPDATE products SET stock = stock - $1 WHERE id = $2 AND stock >= $1 RETURNING stock",
        body.quantity,
        product_id,
    )
    if stock is None:
        raise HTTPException(409, "insufficient stock or unknown product")
    await app.state.cache.delete(f"product:{product_id}")
    return {"product_id": product_id, "stock": stock}


@app.post("/products/{product_id}/release")
async def release(product_id: int, body: Reservation):
    await app.state.db.execute(
        "UPDATE products SET stock = stock + $1 WHERE id = $2", body.quantity, product_id
    )
    await app.state.cache.delete(f"product:{product_id}")
    return {"released": body.quantity}
