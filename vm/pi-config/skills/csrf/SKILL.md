---
name: csrf
description: "Find and exploit cross-site request forgery: same-site/cookie conditions, PoC construction, CSRF token bypasses, SameSite Lax/Strict bypasses, Referer checks, and prevention. Use when testing state-changing actions."
---

# Cross-site request forgery (CSRF)

CSRF induces a logged-in victim's browser to send an unintended state-changing
request. Unlike XSS, the attacker cannot read responses (except via XSS or CORS
bugs).

Related skills: `xss-finding`, `cors`, `clickjacking`, `authentication`.

## 1. Conditions for CSRF

- A relevant state-changing action (email change, password change, transfer,
  admin action, etc.)
- Session handled by cookies (or ambient credentials like Basic auth / client
  certs) sent automatically cross-site
- No unpredictable parameters (or token validation is flawed)

Browsers include cookies if `SameSite` allows; cross-site POSTs may be blocked
by Lax-by-default.

## 2. Basic PoC

Auto-submitting form:

```html
<form action="https://target/email/change" method="POST">
  <input type="hidden" name="email" value="attacker@example.com">
</form>
<script>document.forms[0].submit();</script>
```

For GET actions, an `<img src="...">` or `location=` may suffice. Host the PoC
on an attacker-controlled page and have the victim visit it while logged in.
In Burp, use "Generate CSRF PoC" from a captured request.

## 3. Bypassing CSRF defenses

### Token validation flaws

- **Method-dependent validation**: POST validates token, GET does not. Switch
  the request to GET (or try PUT/PATCH/DELETE).
- **Token not validated**: remove the token parameter entirely; try blank,
  duplicate, wrong-format token; try sending a token from your own session.
- **Token not tied to session**: app accepts any token in a global pool — use
  your own valid token in the victim's request.
- **Token tied to a non-session cookie** (e.g. `csrfKey`): if the app lets you
  set a cookie in the victim's browser (via another endpoint/subdomain), set
  your cookie + corresponding token and deliver the PoC.
- **Double-submit cookie**: app only checks that request token equals cookie
  token. If you can set a cookie, set both to a known value (or inject via
  header/cookie setting endpoint).
- **Token in header**: if endpoint accepts form without header, omit it.
- **No token on some endpoints/versions**: test alternate API paths, mobile
  endpoints, JSON/form conversions, `_method` overrides.
- **Token leaks**: token exposed in URL/referrer, JS, GET endpoint, or reusable
  across users.

### SameSite bypasses

- **Lax**: cookies sent on top-level GET navigation. If endpoint accepts GET,
  or method override (`_method=POST` in form/query), trigger top-level
  navigation (`document.location = ...`) or a form GET.
- **Strict**:
  - Find an on-site gadget that makes a same-site request (e.g. client-side
    redirect, open redirect, DOM XSS) — a secondary same-site request carries
    Strict cookies.
  - If you have XSS on any subdomain of the same site, you can make same-site
    requests to the target and bypass SameSite (site = eTLD+1).
  - Use a cookie-setting endpoint on a sibling subdomain if cookie scope allows.
- Note: `http` -> `https` on the same host is cross-site for SameSite.

### Referer-based validation

- If validation is skipped when Referer is absent, add
  `<meta name="referrer" content="never">` to the PoC page (or use
  `Referrer-Policy: no-referrer`).
- If validation checks that Referer starts with/contains the target domain:
  - Start with: `http://target.com.attacker.com/...`
  - Contains: `http://attacker.com/?target.com` (set
    `Referrer-Policy: unsafe-url` on attacker page so query string is sent).
- Test with browser defaults (query strings often stripped).

### Login CSRF

If login uses cookie sessions with no CSRF token, attacker can log the victim
into the attacker's account (or link accounts via OAuth without state); useful
for data exfiltration/login CSRF.

## 4. Verification

Use two browser sessions: victim logged in, attacker page in the same browser.
Confirm the victim's state changed. In labs, the victim visits the exploit URL.
Be careful not to trigger irreversible actions on real targets.

## 5. Prevention

- Use per-session, cryptographically random, unpredictable anti-CSRF tokens on
  all state-changing requests; validate server-side and tie to user session.
- Set `SameSite=Lax` or `Strict` on session cookies; use `Secure` and `__Host-`
  prefix.
- Validate `Origin` and `Referer`; but don't rely solely on Referer.
- Require re-authentication for sensitive actions; use `POST` for state changes.
- Do not allow GET/HEAD to perform state changes.
- For APIs, require non-simple content types (JSON) + CSRF tokens or custom
  headers; validate `Content-Type` and reject form/GET where not needed.
- Note: XSS defeats CSRF tokens; prevent XSS too.
