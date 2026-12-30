# Postmortem 05: Memory leak in payments

Lab incident, 30 December 2026. Blameless format.

## Impact
One OOM restart left 4 orders `payment_unknown`. None was charged.

## Root cause
Every receipt (512 KB) was kept in an unbounded list.

## Why the first test did not restart the container
The memory limit allowed swap, so the container swapped (about 99 MB) instead.

## Fix
Keep only the last 20 receipts and set `memswap_limit` equal to `mem_limit`.

## Result
Peak memory went from about 277 MB to 75 MB.
