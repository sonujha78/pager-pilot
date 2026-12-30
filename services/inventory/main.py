import asyncio
import random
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


from prometheus_client import Counter

REBUILDS = Counter("inventory_popular_rebuilds", "Popular list rebuilt from the database")


@app.get("/popular")
async def popular():
    cache = app.state.cache
    cached = await cache.get("popular")
    if cached:
        return json.loads(cached)

    lock = cache.lock("popular:lock", timeout=5, blocking=False)
    if await lock.acquire():
        try:
            REBUILDS.inc()
            rows = await app.state.db.fetch(
                "SELECT product_id, sum(quantity) AS units FROM orders "
                "GROUP BY product_id ORDER BY units DESC LIMIT 10"
            )
            result = [dict(r) for r in rows]
            data = json.dumps(result)
            await cache.set("popular", data, ex=10 + random.randint(0, 3))
            await cache.set("popular:stale", data, ex=300)
            return result
        finally:
            await lock.release()

    stale = await cache.get("popular:stale")
    if stale:
        return json.loads(stale)
    for _ in range(30):
        await asyncio.sleep(0.1)
        cached = await cache.get("popular")
        if cached:
            return json.loads(cached)
    raise HTTPException(503, "popular list is being rebuilt")
