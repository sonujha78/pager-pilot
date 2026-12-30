#!/usr/bin/env bash
# Releases stock held by orders stuck in 'pending' before payment was attempted.
set -euo pipefail
cd "$(dirname "$0")/.."
sql() { docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U shop -d shop -c "$1"; }

report="SELECT status, count(*), sum(quantity) AS units FROM orders GROUP BY status ORDER BY status"
sql "$report"
[ "${1:-}" = "--apply" ] || { echo "Dry run. Use --apply to fix."; exit 0; }

sql "WITH failed AS (
  UPDATE orders SET status = 'failed'
  WHERE status = 'pending' AND created_at < now() - interval '1 minute'
  RETURNING product_id, quantity
), totals AS (
  SELECT product_id, sum(quantity) AS units FROM failed GROUP BY product_id
)
UPDATE products p SET stock = p.stock + t.units FROM totals t WHERE p.id = t.product_id"
sql "$report"
