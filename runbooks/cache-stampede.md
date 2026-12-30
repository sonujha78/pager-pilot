# CacheStampede

## Check
1. Compare the rebuild rate with the cache TTL.
2. Look for latency spikes at each expiry, without errors.

## Fix
Let one request rebuild (lock), serve stale data to the rest and add TTL jitter.
A longer TTL only makes the spikes less frequent.

## Verify
`increase(inventory_popular_rebuilds_total[1m])` stays at 12 or lower.
