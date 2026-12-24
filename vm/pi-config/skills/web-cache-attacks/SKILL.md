---
name: web-cache-attacks
description: "Find and exploit web cache poisoning and web cache deception: unkeyed inputs, cache busters, cache-key/rule discrepancies, path delimiters, normalization, and cache poisoning/deception exploitation. Use when CDNs/proxies/caches are in scope."
---

# Web cache poisoning and deception

Two related cache attacks:

- **Cache poisoning**: inject malicious content into a cached response served to
  other users (XSS, redirect, etc.).
- **Cache deception**: trick the cache into storing a victim's private dynamic
  response so the attacker can retrieve it.

For XSS-specific header/cache tricks (No-Vary-Search, Content-Type overrides,
reporting headers), see `xss-header-and-cache`.

## 1. Web cache poisoning

Cache key = subset of request components (often path + query + Host). Anything
not in the key is **unkeyed** and can be used to influence the response.

### Methodology

1. **Identify unkeyed inputs**:
   - Headers: `X-Forwarded-Host`, `X-Forwarded-Scheme`, `X-Forwarded-For`,
     `X-Host`, `X-Original-URL`, `X-Rewrite-URL`, `Forwarded`, `Via`,
     `Referer`, `User-Agent`, custom headers.
   - Query parameters excluded from the cache key; fat GET bodies; cookies if
     not keyed.
   - Use Burp Param Miner ("Guess headers") or manually add random values and
     diff responses. Use a unique cache buster on every request.
2. **Elicit a harmful response**:
   - Reflected/sanitized input in HTML/JS/attributes (XSS).
   - Absolute URL generation from Host/X-Forwarded-Host (redirects, script
     URLs, canonical links).
   - `X-Forwarded-Scheme: nothttps` to force redirects; unkeyed params used in
     JS.
   - Cache key normalization differences (case, encoding, path/query order,
     delimiters).
3. **Get it cached**:
   - Determine cacheability by extension/content-type/route/status/cache headers.
   - Look at `X-Cache: hit/miss`, `Age`, `Cache-Control`, `Vary`, response time.
   - Use the same cache key as the victim; remove the cache buster only when
     verifying the poisoned cache.

### Variants

- **Unkeyed query parameters**: attacker adds `?utm=...` or param not keyed,
  reflected in page; cache stores poisoned response for the canonical URL.
- **Fat GET**: cache keys only URL, back-end accepts a body on GET; inject via
  body.
- **Parameter cloaking**: cache and back-end disagree on parameter separators
  (`;`, `&`, encoded), so one parameter is unkeyed.
- **Cache key injection**: newline/parameter injection in cache key components.
- **DOM-based cache poisoning**: unkeyed data reaches a client-side sink after
  cache.

## 2. Web cache deception

The cache stores a dynamic/private response because it thinks the request is
for a static resource, based on URL/path rules.

### Cache rule types

- Static extension rules (`.css`, `.js`, `.ico`, `.exe`)
- Static directory rules (`/static`, `/assets`, `/images`)
- Exact file name rules (`robots.txt`, `favicon.ico`, `index.html`)

### Methodology

1. Find a GET/HEAD endpoint returning private data (account profile, API
   data, sessions). Review raw responses, not just rendered page.
2. Use a unique **cache buster** on each test request to avoid stale results.
3. Detect caching via `X-Cache`, `Cache-Control`, `Age`, response time.
4. Find discrepancies between cache and origin path parsing:
   - **Path mapping**: origin ignores extra path segment (`/api/orders/123/foo`
     still returns order); append static extension (`.../foo.js`) to match
     cache rule.
   - **Delimiters**: characters treated as path delimiters by origin but not
     cache (e.g. `;` in Spring, `.` in Rails, `%00` in OpenLiteSpeed):
     `/profile;foo.css`, `/profile.ico`.
   - **Delimiter decoding**: encoded delimiters (`%23`, `%3f`, `%00`, `%0a`,
     `%09`) decoded by one parser and not the other.
   - **Normalization**: path traversal/dot segments:
     - Origin normalizes, cache doesn't: `/static/..%2fprofile`
     - Cache normalizes, origin doesn't: `/profile;%2f%2e%2e%2fstatic`
     - Exact file rule: `/profile%2f%2e%2e%2findex.html`
5. Craft malicious URL; victim visits it while logged in; response gets cached
   under a key you can request (same URL) to retrieve victim data.

Test all ASCII delimiters (turn off Burp Intruder encoding) and encoded
non-printables. Be careful: browsers encode some chars (`{}<>`) and truncate at
`#`; use encoded versions where decoders differ.

## 3. Verification and safety

- Use unique cache busters while probing to avoid poisoning real users.
- Only poison/clean cache on authorized targets; use a unique path/canary and
  clear or wait out cache TTL.
- Confirm victim-side behavior with a separate clean session (or simulated
  victim) and show cached response headers.

## 4. Prevention

**Poisoning**:
- Include all inputs that affect the response in the cache key, or strip/ignore
  them; disable unused headers; don't support fat GET.
- Normalize/validate request paths and headers at cache/origin; keep CDN
  features updated.
- Avoid reflecting unkeyed inputs; set `Vary` appropriately.
- Treat cached responses as public content.

**Deception**:
- Mark dynamic/private responses `Cache-Control: no-store, private`; ensure CDN
  rules cannot override.
- Enable CDN defenses like Cloudflare Cache Deception Armor; verify response
  `Content-Type` matches requested extension.
- Align URL parsing/normalization between cache and origin.
