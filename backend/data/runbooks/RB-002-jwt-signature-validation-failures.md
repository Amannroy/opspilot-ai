---
id: RB-002
title: JWT signature validation failures after signing key rotation
services: auth-service, api-gateway
owner_team: Identity
last_reviewed: 2026-12-02
---
# RB-002: JWT signature validation failures after signing key rotation

> Fictional ShopKart runbook for the OpsPilot AI demo.

## Background
auth-service signs access tokens (JWT, RS256). Each token header contains a `kid` (key id). api-gateway validates tokens using the public keys published at `/.well-known/jwks.json` and keeps them in a local JWKS cache.

## Symptoms
- Login succeeds (HTTP 200) but the next authenticated request returns **401 Unauthorized**.
- Users who logged in **before** a key rotation keep working; new logins fail.
- Gateway logs show `kid '<id>' not found in cached JWKS` or `signature verification failed`.
- Sharp rise in 401 rate and forced logouts; often a rise in requests as users retry logging in.

## Common causes
1. **Stale JWKS cache**: the gateway has not refreshed keys since the rotation (long refresh interval, refresh-on-unknown-kid disabled).
2. **Key published too late**: the new key started signing before it was published in JWKS.
3. **Configuration mismatch**: services configured with different issuers or a hard-coded public key.
4. **Clock skew** causing `nbf`/`exp` failures (shows as "token not yet valid", not as unknown kid).

## Diagnosis steps
1. Compare the `kid` in newly issued tokens with the `cached_kids` the gateway reports.
2. Check the auth-service rotation logs and the time the new key became active.
3. Check the gateway JWKS cache age and refresh configuration.
4. Confirm the database and auth-service health are normal, to rule out unrelated outages.

## Mitigation (requires human approval)
- Trigger a manual JWKS refresh on all gateway instances, or restart them to reload keys.
- Enable `refresh_on_unknown_kid` with rate limiting.
- If refresh is not possible quickly, temporarily re-activate the previous signing key in auth-service.

## Prevention
- Publish new keys in JWKS at least one full gateway refresh interval **before** they start signing.
- Keep the previous key in JWKS until all tokens signed with it have expired.
- Alert on unknown-kid counts.

## Escalation
Identity team owns auth-service and api-gateway. Severity is usually **high** (users cannot use their accounts, but browsing works).
