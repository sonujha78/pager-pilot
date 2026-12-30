#!/usr/bin/env bash
# Grows the orders table so the unindexed customer lookup becomes slow.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U shop -d shop << 'SQL'
DROP INDEX IF EXISTS orders_customer_created_idx;
INSERT INTO orders (idempotency_key, customer_id, product_id, quantity, status, created_at)
SELECT 'seed-' || i, 1 + (random() * 99999)::int, 1 + (i % 100), 1, 'confirmed',
       now() - random() * interval '365 days'
FROM generate_series(1, 3000000) AS i
ON CONFLICT (idempotency_key) DO NOTHING;
ANALYZE orders;
SQL
