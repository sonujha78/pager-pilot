#!/usr/bin/env bash
# Concurrent traffic on one hot cache key.
end=$((SECONDS + ${1:-90}))
while [ "$SECONDS" -lt "$end" ]; do
  seq 200 | xargs -P 40 -I{} curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8088/api/popular
done | sort | uniq -c
