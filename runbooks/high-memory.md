# HighMemory

## Check
1. Memory that only grows and drops only on restart suggests a leak.
2. Check the restart count and swap usage.

## Fix
Mitigate with `docker compose restart payments`, then fix the code.

## Data repair
Check the charge for every `payment_unknown` order before changing it.
