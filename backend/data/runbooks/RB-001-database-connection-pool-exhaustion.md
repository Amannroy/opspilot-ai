---
id: RB-001
title: Database connection pool exhaustion
services: payment-service, order-service, catalog-service
owner_team: Platform
last_reviewed: 2026-11-28
---
# RB-001: Database connection pool exhaustion

> Fictional ShopKart runbook for the OpsPilot AI demo.

## Symptoms
- Requests hang for roughly the pool timeout (often 30 s) and then fail with HTTP 503 or 500.
- Application logs show errors such as `QueuePool limit of size N overflow 0 reached` or `timeout waiting for connection`.
- Readiness checks fail with "db pool exhausted" while the liveness check still passes.
- The database server itself is usually NOT at its own `max_connections` limit; the bottleneck is the application-side pool.

## Common causes
1. **Connection leak**: code checks out a connection and does not return it (missing `close()`, missing context manager, exception path skips cleanup).
2. **Long-running transactions**: batch jobs or reconciliation jobs holding a connection for minutes, often visible as `idle in transaction` sessions.
3. **Background jobs sharing the request pool**: a job running in the request thread pool consumes connections meant for user traffic.
4. **Traffic spike** larger than pool capacity (check whether requests per minute actually increased).

## Diagnosis steps
1. Check pool metrics: `in_use`, `waiting`, pool size. `in_use == size` with `waiting > 0` confirms exhaustion.
2. Check database sessions: count of `idle in transaction` and the longest transaction duration per client.
3. Search logs for "connection checked out for" warnings to identify which code path or job holds connections.
4. Correlate the start time with recent deploys or configuration changes.
5. Confirm request volume is normal, to rule out a pure traffic spike.

## Mitigation (requires human approval)
- If a recent release introduced the leak, **roll back** to the previous version.
- Pause or disable the offending background job.
- Restarting instances frees connections temporarily but does not fix a leak; expect recurrence.
- Increasing pool size only delays exhaustion when there is a leak; do not use it as the fix.

## Prevention
- Use context managers for all connections; set statement and idle-in-transaction timeouts.
- Run batch jobs with a separate, small connection pool.
- Alert when pool `waiting > 0` for more than 2 minutes.

## Escalation
Page the owning service team (Payments for payment-service) and Platform for database health. Severity is usually **critical** when checkout is affected.
