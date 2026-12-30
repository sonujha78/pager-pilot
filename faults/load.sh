#!/usr/bin/env bash
end=$((SECONDS + ${1:-60}))
while [ "$SECONDS" -lt "$end" ]; do
  curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8088/api/orders \
    -H 'Content-Type: application/json' -H "Idempotency-Key: load-$(date +%s%N)" \
    -d "{\"customer_id\":$((RANDOM % 100 + 1)),\"product_id\":$((RANDOM % 100 + 1)),\"quantity\":1}"
  sleep 0.2
done | sort | uniq -c
