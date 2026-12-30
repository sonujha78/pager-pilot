# HighErrorRate

## Check
1. Which service is failing? Start with the deepest one in the call chain.
2. Read its error logs in Loki and note the exception.
3. Compare the alert start time with `deploys/history.jsonl`.

## Fix
If errors started right after a deploy, roll back to the previous tag:
`./scripts/deploy.sh <previous-tag> "rollback"`

## Verify
5xx rate drops below 5% and new orders are confirmed.

## Follow up
Find orders left in `pending`; their stock may still be reserved.
