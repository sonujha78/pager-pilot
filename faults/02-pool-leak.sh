#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp services/orders/* "$tmp/"
python3 - "$tmp/main.py" << 'PY'
import sys
path = sys.argv[1]
code = open(path).read()
good = '    return await finish(order_id, "confirmed")\n'
bad = ('    conn = await db.acquire()\n'
       '    await conn.fetchval("SELECT count(*) FROM orders WHERE customer_id = $1", body.customer_id)\n' + good)
assert good in code
open(path, "w").write(code.replace(good, bad))
PY
docker build -q -t pager-pilot-orders:v3 "$tmp"
./scripts/deploy.sh v3 "feat: show customer order history"
