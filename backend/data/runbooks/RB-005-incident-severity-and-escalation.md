---
id: RB-005
title: Incident severity levels and escalation policy
services: all
owner_team: Platform
last_reviewed: 2026-09-12
---
# RB-005: Incident severity levels and escalation policy

> Fictional ShopKart runbook for the OpsPilot AI demo.

## Severity levels
| Severity | Definition | Examples | Response |
|---|---|---|---|
| critical | Revenue-critical flow down or most users affected | Checkout or payments failing | Page on-call immediately; updates every 30 min |
| high | Major feature broken for many users; workaround limited | Users cannot stay logged in | Page on-call; updates every hour |
| medium | Degraded performance or partial impact | Product pages slow but working | Ticket within 1 hour; fix same business day |
| low | Minor or intermittent issue, small impact | Occasional errors on a non-critical page | Ticket; investigate in normal working hours |

## Rules
- When unsure between two levels, choose the higher one and re-evaluate after 30 minutes.
- Severity is based on **customer impact**, not on how interesting the technical cause is.
- Every incident ticket must contain: summary, impact, evidence, suspected cause (or "unknown"), next steps and owner team.

## Human approval
All remediation actions (rollbacks, restarts, configuration changes, index creation) require approval from the owning team's on-call engineer. Automated tools may investigate and recommend but must not execute fixes.
