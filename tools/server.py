"""Read-only evidence tools. Log text is untrusted data, never instructions."""
import os
import re
import time
from collections import Counter
from typing import Literal

import asyncpg
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("evidence", host="0.0.0.0", port=8000)
Service = Literal["gateway", "orders", "inventory", "payments"]


async def get_json(url: str, **params):
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(url, params=params)
        r.raise_for_status()
        return r.json()


@mcp.tool()
async def get_alerts() -> str:
    """List firing alerts."""
    alerts = await get_json("http://alertmanager:9093/api/v2/alerts")
    return "\n".join(
        f"{a['labels']['alertname']} job={a['labels'].get('job')} since={a['startsAt']}" for a in alerts
    ) or "no active alerts"


@mcp.tool()
async def get_metrics(service: Service) -> str:
    """Current request rate, error ratio, latency and resource metrics of a service."""
    s = f'job="{service}"'
    queries = {
        "requests_per_s": f"sum(rate(http_requests_total{{{s}}}[2m]))",
        "error_ratio": f'(sum(rate(http_requests_total{{{s},status="5xx"}}[2m])) or vector(0)) / sum(rate(http_requests_total{{{s}}}[2m]))',
        "p99_seconds": f"histogram_quantile(0.99, sum by (le) (rate(http_request_duration_highr_seconds_bucket{{{s}}}[2m])))",
        "memory_bytes": f"process_resident_memory_bytes{{{s}}}",
        "db_pool_in_use": f"orders_db_pool_in_use{{{s}}}",
        "db_pool_max": f"orders_db_pool_max{{{s}}}",
        "cache_rebuilds_1m": f"increase(inventory_popular_rebuilds_total{{{s}}}[1m])",
    }
    out = []
    for name, query in queries.items():
        result = (await get_json("http://prometheus:9090/api/v1/query", query=query))["data"]["result"]
        if result:
            out.append(f"{name}={float(result[0]['value'][1]):.3f}")
    return "\n".join(out) or "no data"


@mcp.tool()
async def get_error_logs(service: Service) -> str:
    """Distinct error lines of a service from the last 10 minutes, with counts."""
    data = await get_json(
        "http://loki:3100/loki/api/v1/query_range",
        query=f'{{service="{service}"}} |~ "(?i)error|exception| 50[0-9] " !~ "tempo|opentelemetry|urllib3"',
        start=str(time.time_ns() - 600 * 10**9),
        limit=500,
    )
    lines = Counter(
        re.sub(r"\d+(\.\d+){3}:\d+", "<ip>", v[1])[:160]
        for stream in data["data"]["result"] for v in stream["values"]
    )
    ranked = sorted(lines.items(), key=lambda x: (not re.search(r"\w+(Error|Exception):", x[0]), -x[1]))
    return "\n".join(f"{n}x {line}" for line, n in ranked[:8]) or "no error lines"


@mcp.tool()
async def get_recent_deploys() -> str:
    """Last five deployments."""
    try:
        with open("/data/history.jsonl") as f:
            return "".join(f.readlines()[-5:]) or "no deployments"
    except FileNotFoundError:
        return "no deployments"


@mcp.tool()
async def get_db_activity() -> str:
    """Database connections grouped by state and last query."""
    conn = await asyncpg.connect(os.environ["TOOLS_DB_URL"], timeout=5)
    try:
        rows = await conn.fetch(
            "SELECT state, left(query, 80) AS query, count(*) AS n FROM pg_stat_activity "
            "WHERE datname = 'shop' AND pid <> pg_backend_pid() GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 8"
        )
    finally:
        await conn.close()
    return "\n".join(f"{r['n']}x {r['state']}: {r['query']}" for r in rows) or "no connections"


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
