# Postmortem 01: Bad deployment of orders

Lab incident, 30 December 2026. Blameless format.

## Impact
- 354 order requests failed with HTTP 500.
- 354 orders were left `pending`, holding 354 units of stock.
- No payment was attempted for them.

## Timeline (UTC)
| Time | Event |
|---|---|
| 05:07:58 | orders v2 deployed |
| 05:08:39 | HighErrorRate fired for orders and gateway (41s after deploy) |
| 05:09:34 | Rolled back to v1 (96s after deploy) |

## Root cause
The release read `price` instead of `price_cents` from the inventory response.
The error happened after stock was reserved and before payment.

## Why it reached users
- No contract test between orders and inventory.
- `/health` only checks the database, so the deploy looked healthy.
- No canary or smoke test after deploy.

## Recovery
Rollback, then `scripts/reconcile-orders.sh --apply`.
This script is safe only when pending orders are known to be unpaid.

## Action items
- [ ] Add a smoke order to `scripts/deploy.sh` with automatic rollback.
- [ ] Add a contract test in CI.
- [ ] Release reserved stock when order processing crashes.
