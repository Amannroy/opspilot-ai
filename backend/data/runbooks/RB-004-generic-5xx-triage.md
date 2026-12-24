---
id: RB-004
title: Generic HTTP 5xx error triage
services: api-gateway, order-service, payment-service, catalog-service, auth-service
owner_team: Platform
last_reviewed: 2026-10-30
---
# RB-004: Generic HTTP 5xx error triage

> Fictional ShopKart runbook for the OpsPilot AI demo.

Use this runbook when 5xx errors are reported but the cause is not obvious.

## First questions
1. **Is it new?** Compare the current error rate with the previous days. A stable low error rate may be a long-standing baseline, not an incident.
2. **How widespread?** One endpoint, one service, or everything?
3. **What changed?** Deploys, configuration changes, migrations, feature flags, dependency incidents.

## Evidence to collect before concluding
- Application logs **from the failing service itself** (not only the gateway), including stack traces.
- Example failing request IDs or trace IDs and whether specific users, orders or inputs fail consistently.
- Exact start time of the errors and the deploy history around it.
- Dependency health: databases, caches, third-party APIs.

## Interpreting gateway-only evidence
Gateway logs saying `upstream responded 500` only show **where** the error surfaced, not **why**. Do not name a root cause from gateway logs alone. If the service's own logs are missing (for example because log shipping is delayed), report this as missing information.

## Next steps when evidence is insufficient
- Restore or directly fetch the failing service's logs.
- Reproduce with a known failing ID if available.
- Add temporary error logging with stack traces if none exist.
- Keep the incident open at low severity until evidence identifies a cause.

## Escalation
Route to the team owning the failing service. Severity depends on impact; intermittent errors affecting under 5% of requests on a non-critical path are usually **low**.
