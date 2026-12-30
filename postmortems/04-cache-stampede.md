# Postmortem 04: Cache stampede on popular products

Lab incident, 30 December 2026. Blameless format.

## Impact
No errors, high latency on the popular products endpoint.

## Root cause
On every cache expiry, concurrent requests all ran the same heavy aggregation.

## Fix
Rebuild lock, stale copy for waiting requests and TTL jitter.

## Result (90 s load, 40 concurrent)
| Measure | Before | After |
|---|---|---|
| Database rebuilds | 241 | 8 |
| Requests served | 10800 | 16000 |

## Action items
- [ ] Apply the same pattern to other expensive cached queries.
- [ ] Precompute the popular list in a background job.
