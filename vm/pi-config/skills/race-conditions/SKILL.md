---
name: race-conditions
description: "Find and exploit race conditions: limit overruns, TOCTOU, multi-endpoint and single-endpoint collisions, hidden multi-step sequences, partial construction, and timing attacks. Covers Burp single-packet/last-byte sync and Turbo Intruder."
---

# Race conditions

Race conditions occur when concurrent requests hit the same data during a race
window, producing unintended states. Common classes: limit overruns, multi-step
workflow collisions, partial construction, and time-sensitive token generation.

Related skills: `business-logic`, `authentication`, `file-upload`, `web-llm-attacks`.

## 1. Classes

- **Limit overrun / TOCTOU**: redeem a coupon/gift card multiple times, withdraw
  more than balance, reuse CAPTCHA, bypass rate limit, like/rate multiple times.
  State transitions through a temporary sub-state before the record updates.
- **Multi-endpoint**: requests to different endpoints interact on the same
  record (e.g. pay then add cart items before order confirmation).
- **Single-endpoint**: parallel requests with different values to one endpoint
  collide (e.g. two password-reset requests update the same session's user/token
  fields, mixing victim user ID with attacker's token).
- **Hidden multi-step**: one HTTP request transitions through invisible
  sub-states (e.g. login sets session then enforces MFA; race a sensitive
  authenticated endpoint during the temporary state).
- **Partial construction**: object created in multiple DB statements leaving a
  temporary state (e.g. user exists with uninitialized API key); send a matching
  empty/null/array value to authenticate during the window.
- **Time-sensitive**: tokens generated from timestamps rather than randomness;
  trigger two resets at the same timestamp to collide tokens.

## 2. Tooling

- **Burp Repeater**: group requests → "Send group in parallel".
  - HTTP/2: single-packet attack (20-30 requests in one TCP packet).
  - HTTP/1: last-byte synchronization.
- **Turbo Intruder** for complex timing/many requests:
  ```python
  engine = RequestEngine(endpoint=target.endpoint,
                          concurrentConnections=1,
                          engine=Engine.BURP2)
  for i in range(20):
      engine.queue(target.req, gate='1')
  engine.openGate('1')
  ```
- Connection warming: prepend an inconsequential GET to smooth connection setup
  delays. If needed, trigger rate/resource limits with dummy requests to align
  server-side delays.
- For single-endpoint/session collisions, PHP session handlers may serialize
  requests per session — use different session tokens per request if needed.
- For partial construction, use array/empty-value syntaxes: `param[]=`, `param`,
  `api-key[]=`, `null`.

## 3. Methodology

1. **Predict collisions**: focus on security-critical endpoints that touch the
   same record; ask whether two requests can collide.
2. **Probe**: benchmark sequential "send group in sequence" behavior, then send
   parallel with the same requests. Look for ANY deviation: response status/body,
   timing, emails, database state, subsequent behavior.
3. **Prove**: reduce to minimal requests, understand ordering, reproduce
   reliably; then maximize impact (multiple discounts, account takeover, MFA
   bypass, data exfil).

## 4. Verification

Use test accounts/coupons/items and reversible actions. Capture parallel
request/response evidence and before/after state. Avoid DoS or affecting other
users.

## 5. Prevention

- Make sensitive state changes atomic via database transactions/concurrency
  controls (check and update in one transaction, row locks, unique constraints).
- Avoid hidden sub-states; enforce MFA/authorization atomically before granting
  session capabilities.
- Use idempotency keys/one-time tokens for single-use operations.
- Apply rate limits/resource limits with atomic counters.
- Keep session state consistent (update variables in batch; beware ORM
  transaction hiding).
- Use cryptographically secure random tokens, never timestamps alone.
- Use datastore integrity constraints as defense-in-depth.
