#!/usr/bin/env bash
# Deploys a payments build with an unbounded receipt list.
# Restore: docker compose build payments && docker compose up -d payments
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp services/payments/* "$tmp/"
sed -i 's/^RECEIPTS = deque(maxlen=20)$/RECEIPTS = []/' "$tmp/main.py"
grep -q '^RECEIPTS = \[\]$' "$tmp/main.py"
docker build -q -t pager-pilot-payments:latest "$tmp"
docker compose up -d --no-build --wait payments
