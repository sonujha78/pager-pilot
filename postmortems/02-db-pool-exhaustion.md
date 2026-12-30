# Postmortem 02: Database connection pool exhaustion

Lab incident, 30 December 2026. Blameless format.

## Impact
- 4 orders succeeded and 9 requests returned 504 during the test load.
- Order 427 was charged but left `pending`; it was confirmed manually.

## Root cause
Release v3 acquired a connection on every order and never released it.
All 5 pooled connections stayed idle and new queries waited forever.

## Detection
DBPoolExhausted, gateway HighErrorRate and gateway HighLatencyP99.

## Action items
- [ ] Use `async with pool.acquire()` everywhere.
- [ ] Add an acquire timeout so requests fail fast.
- [ ] Make order reconciliation check payments first.

## Deploy history
{"time":"2026-12-30T05:33:05Z","service":"orders","from":"v1","to":"v3","change":"feat: show customer order history"}
{"time":"2026-12-30T05:40:20Z","service":"orders","from":"v3","to":"v1","change":"rollback"}
```
