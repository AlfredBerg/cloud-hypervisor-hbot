---
name: ssrf
description: "Find and exploit server-side request forgery: loopback/internal service access, blacklist and whitelist bypasses, DNS/URL parser tricks, blind OAST, cloud metadata, and prevention. Use when URLs, hostnames, or fetch parameters are user-controlled."
---

# Server-side request forgery (SSRF)

SSRF lets an attacker make the server send requests to unintended locations,
often reaching internal services, cloud metadata, or back-end networks. It is
similar to abusing a built-in proxy.

Related skills: `xxe`, `host-header-attacks`, `api-testing`, `web-llm-attacks`.

## 1. Identify SSRF entry points

Look for inputs that contain or influence URLs/hosts:

- URL parameters (`url=`, `stockApi=`, `path=`, `webhook=`, `image=`)
- Partial URLs/hostnames (scheme/host/path assembled server-side)
- JSON/XML fields, webhooks, import/URL-upload features
- PDF/screenshot/preview generators, image proxies, link unfurlers
- XML with external entities/URLs (XXE -> SSRF)
- `Referer` headers or analytics systems that visit referring URLs
- HTTP Host header routing/absolute URL generation (cross-link
  `host-header-attacks`)

## 2. Basic exploitation

- **Against the server**: `http://127.0.0.1/admin`,
  `http://localhost/admin`, `http://[::1]/admin`, or internal ports.
- **Against back-end systems**: `http://192.168.0.68/admin` or other private
  ranges found via recon.
- Look for trust relationships: admin functionality may be accessible from
  loopback or internal IPs without authentication.
- Try different schemes: `http`, `https`, `file://`, `gopher://`, `dict://`,
  `ftp://`, `data://` where the HTTP client supports them.
- Cloud metadata endpoints (if target is in cloud): `169.254.169.254`,
  `metadata.google.internal`, etc.; access may require headers/paths.

## 3. Bypassing filters

### Blacklist filters

Blocked `127.0.0.1`, `localhost`, or `/admin`? Try:

- Alternative IP representations: `2130706433` (decimal), `017700000001`
  (octal), `127.1`, `0x7f000001`, `0177.0.0.1`, `[::ffff:127.0.0.1]`,
  `0.0.0.0`, `127.0.0.1.nip.io`, DNS rebinding
- A domain you control resolving to `127.0.0.1`
- URL encoding/case/obfuscation of blocked strings
- Redirects: a URL you control that 302s to the target; try different redirect
  codes and schemes (`http` -> `https`)
- Double encoding or parser-differential encodings (`%252f`, Unicode, `\`, `@`,
  `#`, `?`, semicolons)
- CRLF/header injection into the outbound request where relevant

### Whitelist filters

If input must match an allowed host/prefix:

- Userinfo trick: `https://expected-host:fakepassword@evil-host`
- Fragment: `https://evil-host#expected-host`
- DNS hierarchy: `https://expected-host.evil-host`
- Append/embed allowed host in query/path: `https://evil-host/?x=expected-host`
- URL-encode/double-encode characters so the filter and URL parser disagree
- Duplicate/extra `@`, backslashes, `#`, `?`, `;`, and port syntax
- Open redirect on an allowed domain: `https://allowed/redirect?to=http://internal/`
  (SSRF client follows redirects)
- Combine techniques; check the actual request the server makes.

## 4. Blind SSRF

If the response is not returned:

- Use an OAST collector (DNS/HTTP) to confirm the server made the request.
- Time-based detection for filtered/firewalled targets.
- Try internal IPs/ports and observe timing/status differences.
- Blind SSRF can lead to RCE via internal services (Redis, Elasticsearch, etc.),
  especially with `gopher://` or HTTP PUT/CRLF primitives.

## 5. Verification

Confirm with a controlled external collector and/or by retrieving a known
internal-only resource. Use `bctl`/Burp for requests. Avoid scanning internal
networks aggressively without authorization.

## 6. Prevention

- Allowlist permitted destinations (exact hosts/schemes/ports) and resolve +
  validate after DNS resolution; block private/loopback/link-local ranges unless
  required.
- Disable redirects or re-validate each redirect target.
- Use a dedicated egress proxy / network segmentation; block access to cloud
  metadata endpoints (IMDSv2, link-local blocking).
- Do not pass raw URLs to HTTP clients; parse and reconstruct URLs safely.
- Restrict protocols to `http`/`https` only.
