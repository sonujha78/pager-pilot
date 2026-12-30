# Postmortem 03: Slow order history from a missing index

Lab incident, 30 December 2026. Blameless format.

## Impact
No errors, but high latency on order history (p99 above 1s).

## Root cause
The new history endpoint filtered `orders` by `customer_id` without an index.
With 3 million rows, each lookup scanned the whole table.

## Fix
Composite index on `(customer_id, created_at DESC)`, built concurrently.

## Result
| Measure | Before | After |
|---|---|---|
| Query time | 83.7 ms | 0.216 ms |
| Throughput | about 21 req/s | about 187 req/s |

63 of 63 orders succeeded while the index was being built.

## Action items
- [ ] Review query plans for new endpoints.
- [ ] Load test with production-sized data.
