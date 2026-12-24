---
name: host-header-attacks
description: "Find and exploit HTTP Host header attacks: password reset poisoning, web cache poisoning, routing-based SSRF, auth bypass, virtual host brute force, exploit via Host override headers, and prevention. Use when absolute URLs or routing rely on Host."
---

# HTTP Host header attacks

The `Host` header selects the virtual host/back-end. If the app trusts it
unsafely for absolute URLs, routing, or security decisions, attackers can poison
links/caches, redirect password-reset tokens, or reach internal hosts.

Related skills: `web-cache-attacks`, `ssrf`, `authentication`, `access-control`,
`xss-header-and-cache`.

## 1. Identify trust in Host

Send an arbitrary `Host` (e.g. `Host: attacker.example`) and observe whether it
appears in:

- Password reset / signup / invitation links (email content)
- Absolute URLs in HTML (`<link>`, `<script>`, canonical, redirects)
- Cacheable responses (cache poisoning)
- Routing/access decisions (vhost, admin panel)
- Error pages / debug info

Also test host override headers that proxies/frameworks may honor:

```text
X-Forwarded-Host
X-Forwarded-Server
X-Host
X-Original-Host
Forwarded
X-Forwarded-Scheme
```

## 2. Common attacks

### Password reset poisoning

If reset emails generate a URL from the Host header, set `Host: attacker.example`
(or `X-Forwarded-Host`) when requesting a reset for the victim. The victim's
reset token is emailed to the attacker-controlled domain/link; use it to reset
the victim's password.

- Try `Host` with port, different scheme via `X-Forwarded-Scheme`, and
  subdomains.
- Some reset flows only use Host for the email link but validate it later; test
  full flow.

### Web cache poisoning

If an unkeyed Host/override header is reflected into a cached response (e.g.
script URL, redirect, canonical link), poison the cache for other users
(cross-link `web-cache-attacks`, `xss-header-and-cache`).

### Routing-based SSRF / internal host access

If the front-end routes requests to a back-end based on Host, set `Host` to an
internal hostname/IP; some proxies route to public IPs or allow private IPs.
Try `Host: 127.0.0.1`, `Host: internal.example:8080`, absolute-form request
line (`GET http://internal/ HTTP/1.1`), or `X-Forwarded-Host` to reach internal
admin interfaces.

### Virtual host brute-force

Enumerate vhosts by sending a wordlist in Host and comparing responses:
`Host: admin.target.com`, `dev`, `staging`, `internal`, `localhost`, etc.
Use baseline size/status to spot different apps; test `Host: target` with
paths.

### Access control bypass / classic server-side vulns

- If access controls are applied on the front-end using one host/path view but
  the backend routes differently, manipulate Host/absolute URL.
- Host may be inserted into server-side commands, SQL, or logs: test injection
  where reflected/used.
- Connection-state attacks: some servers leave state between requests on a
  reused connection; combine Host manipulation with keep-alive.

### Domain validation bypasses

If the app validates Host against a domain:

- `Host: target.com.attacker.com`
- `Host: attacker.com#target.com`
- `Host: attacker.com@target.com`
- `Host: target.com:80@attacker.com`
- Duplicate Host headers, absolute URL in request line, trailing dot, case
  differences, encoded characters, `X-Forwarded-Host` override.

## 3. Verification

For reset poisoning, use a test account/collector to capture the token/email
link, then prove reset capability on a test account. For cache poisoning use a
cache buster and confirm the cached response. For SSRF, use a callback to prove
the backend request.

## 4. Prevention

- Avoid using Host in absolute URLs; use relative URLs or a configured canonical
  domain.
- If absolute URLs are required, hard-code/validate against an allowlist of
  permitted hosts.
- Reject/ignore unknown Host and override headers (`X-Forwarded-Host`, etc.) at
  the edge; configure trusted proxies explicitly.
- Configure load balancers/reverse proxies to route only to allowlisted
  backends; avoid hosting internal-only vhosts on public servers.
- Don't use Host in security decisions; authenticate/authorize at the app/API.
