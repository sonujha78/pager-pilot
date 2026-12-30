import asyncio
import json
import os
import uuid
from collections import deque
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, Header, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

RECEIPTS = deque(maxlen=20)
LATENCY = int(os.getenv("PAYMENT_LATENCY_MS", "50")) / 1000


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = redis.from_url(os.environ["REDIS_URL"], socket_timeout=1)
    yield
    await app.state.store.aclose()


app = FastAPI(title="payments", lifespan=lifespan)
Instrumentator().instrument(app).expose(app)


class Charge(BaseModel):
    amount_cents: int = Field(gt=0)


@app.get("/health")
async def health():
    await app.state.store.ping()
    return {"status": "ok"}


@app.post("/charges")
async def charge(body: Charge, idempotency_key: str = Header(min_length=8)):
    await asyncio.sleep(LATENCY)
    key = f"charge:{idempotency_key}"
    result = {"charge_id": str(uuid.uuid4()), "amount_cents": body.amount_cents}
    RECEIPTS.append(b"r" * (512 * 1024))
    if await app.state.store.set(key, json.dumps(result), nx=True, ex=86400):
        return result
    saved = json.loads(await app.state.store.get(key))
    if saved["amount_cents"] != body.amount_cents:
        raise HTTPException(409, "idempotency key reused with a different amount")
    return saved
