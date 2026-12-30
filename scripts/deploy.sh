#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tag=$1
change=${2:-no description}
docker image inspect "pager-pilot-orders:$tag" > /dev/null
old=$(grep '^ORDERS_TAG=' .env | cut -d= -f2 || true)
sed -i '/^ORDERS_TAG=/d' .env
echo "ORDERS_TAG=$tag" >> .env
docker compose up -d --no-build --no-deps --wait orders
printf '{"time":"%s","service":"orders","from":"%s","to":"%s","change":"%s"}\n' \
  "$(date -u +%FT%TZ)" "${old:-v1}" "$tag" "$change" >> deploys/history.jsonl
