# DBPoolExhausted

## Check
1. `pg_stat_activity`: idle connections with the same last query suggest a leak.
2. Compare the alert start with `deploys/history.jsonl`.

## Fix
Roll back: `./scripts/deploy.sh <previous-tag> "rollback"`.
A larger pool only delays a leak.

## Data repair
Check payments for every `pending` order before changing it.
Do not run `reconcile-orders.sh` without that check.
