---
id: RB-003
title: Slow database queries and missing indexes
services: catalog-service, order-service, payment-service
owner_team: Catalog
last_reviewed: 2026-11-15
---
# RB-003: Slow database queries and missing indexes

> Fictional ShopKart runbook for the OpsPilot AI demo.

## Symptoms
- API responses succeed (HTTP 200) but are very slow; p95 latency rises from milliseconds to seconds.
- Slow-query log entries with high `duration` and very large `rows_examined`.
- Database CPU climbs steadily; active connections increase because each query holds a connection longer.
- Primary-key lookups stay fast while list, filter and search endpoints are slow.

## Common causes
1. **Missing or dropped index**, often after a schema migration that renamed or replaced a column.
2. Query plan changed to a **sequential scan** (`Seq Scan`) on a large table.
3. N+1 query patterns introduced in new code.
4. Outdated table statistics (needs `ANALYZE`).

## Diagnosis steps
1. Identify the top slow statements and their average duration and call count.
2. Run `EXPLAIN` (or check captured plans): look for `Seq Scan` on large tables where an index scan is expected.
3. Review recent migrations: were indexes dropped, and were matching indexes created for new columns?
4. Compare the start of the slowdown with the migration or deploy time.
5. Check that request volume increase is a consequence (retries) rather than the cause.

## Mitigation (requires human approval)
- Create the missing index **concurrently** (e.g. `CREATE INDEX CONCURRENTLY ... ON products (primary_category_id, popularity_score DESC)`) to avoid locking writes.
- If index creation is not possible quickly, roll back the release that depends on the new query shape.
- Temporarily add caching for the hottest list endpoints.

## Prevention
- Migration review checklist: every dropped index must have a replacement or a written justification.
- Run `EXPLAIN` on changed queries in CI against production-like data volumes.
- Alert on p95 latency and slow-query counts per endpoint.

## Escalation
Catalog team owns catalog-service and catalog-db. Severity is usually **medium** (degraded, not down), raised to high if conversion drops sharply.
