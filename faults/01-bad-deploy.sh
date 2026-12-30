#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp services/orders/* "$tmp/"
sed -i 's/\["price_cents"\]/["price"]/' "$tmp/main.py"
grep -q '\["price"\]' "$tmp/main.py"
docker build -q -t pager-pilot-orders:v2 "$tmp"
./scripts/deploy.sh v2 "refactor: simplify price field"
