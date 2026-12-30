#!/usr/bin/env bash
end=$((SECONDS + ${1:-60}))
while [ "$SECONDS" -lt "$end" ]; do
  shuf -i 1-100000 -n 200 | xargs -P 40 -I{} curl -s -o /dev/null -w '%{http_code}\n' \
    http://127.0.0.1:8088/api/customers/{}/orders
done | sort | uniq -c
