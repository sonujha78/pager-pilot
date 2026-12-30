# HighLatencyP99

## Check
1. Find the slow service in traces.
2. Run `EXPLAIN ANALYZE` on its query. A Seq Scan returning few rows suggests a missing index.

## Fix
Apply the migration in `db/migrations/` using `CREATE INDEX CONCURRENTLY`.
If a concurrent build fails, drop the invalid index before retrying.

## Verify
The plan shows an Index Scan and p99 drops below 1s.
