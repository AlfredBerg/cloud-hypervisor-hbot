---
name: xss-prevention
description: "Prevent and remediate XSS: context-aware output encoding, input validation, safe HTML sanitization, CSP, framework escaping, and response header hygiene. Use for code review, secure design, or proposing fixes after finding XSS."
---

# XSS prevention and remediation

Defense in depth:

1. **Validate input on arrival** (allowlist, reject invalid)
2. **Encode on output** in the exact context (HTML, attribute, JS, URL, CSS)
3. **Use safe APIs/frameworks** and avoid raw HTML sinks
4. **Add CSP** as a last line of defense
5. **Set response headers/cookies safely**

Related skills: `xss-finding`, `xss-context-payloads`, `csp-bypass`,
`xss-filter-evasion`.

## 1. Context-aware output encoding

Apply encoding immediately before output; different contexts need different
encodings.

| Context | Encoding / safe approach |
|---|---|
| HTML text | HTML-entity encode `& < > " '` |
| HTML attribute | Always quote; HTML-encode; do not use unquoted attributes |
| JavaScript string | Unicode-escape non-alphanumerics (`\u003c`, `\u003e`, `\u0027`, etc.); avoid inline JS |
| Event handler / JS-in-HTML | JS-escape first, then HTML-encode (two layers) |
| URL parameter | Percent-encode; allowlist protocols (`https`, `http`) |
| CSS | Avoid untrusted CSS; CSS-escape if unavoidable |
| JSON | Use a JSON serializer; respond with `application/json` |

Examples:

```html
&lt;script&gt; becomes inert text
```

```js
// JavaScript string escape (also escape U+2028/U+2029)
'\u003cscript\u003e'
```

```php
<?php echo htmlentities($input, ENT_QUOTES, 'UTF-8'); ?>
```

```js
function htmlEncode(str){
  return String(str).replace(/[^\w. ]/gi, c => '&#'+c.charCodeAt(0)+';');
}
function jsEscape(str){
  return String(str).replace(/[^\w. ]/gi, c =>
    '\\u'+('0000'+c.charCodeAt(0).toString(16)).slice(-4));
}
```

Note: HTML-encoding alone does not prevent client-side template injection
(AngularJS/Vue decode before evaluating expressions).

## 2. Validate input on arrival

- Prefer allowlists over blocklists: allowed protocols, characters, types,
  lengths, formats.
- Reject invalid input rather than trying to clean it.
- Expected numeric/integer values should be parsed as numbers.
- URL fields should allow only `http:`/`https:` (block `javascript:`, `data:`,
  `vbscript:` unless explicitly safe).
- Do not rely on WAF signatures; they are bypassable.

## 3. Avoid dangerous sinks / use safe APIs

**Prefer**:

- `textContent`, `innerText`, `createTextNode`
- `createElement` + `setAttribute` with validated values
- Framework interpolation (React JSX, Vue `{{ }}`, Angular templates)
- `URL`/`URLSearchParams` parsing with explicit validation

**Avoid / treat as sinks**:

- `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`,
  `createContextualFragment`, `setHTMLUnsafe`
- `eval`, `new Function`, string `setTimeout`/`setInterval`
- `location`/`href`/`src` with untrusted input
- jQuery `.html()`, `.append()`, `.prepend()`, `.wrap()`, `$()` with untrusted
  input
- `dangerouslySetInnerHTML`, Angular `bypassSecurityTrustHtml`, Vue `v-html`
- `postMessage` handlers that render `event.data` without validation

Use `textContent` for untrusted text; if HTML is required, use a maintained
sanitizer (e.g., DOMPurify) with a strict allowlist and monitor for updates.
Remember sanitizers have parser-differential bypasses (mXSS, SVG, entity
overflows, mutation XSS); browser-side sanitization is "least bad", not perfect.

## 4. Content Security Policy

Start restrictive, use nonces/hashes, and avoid host allowlists where possible:

```http
Content-Security-Policy: default-src 'none'; script-src 'nonce-RANDOM' 'strict-dynamic'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'
```

Key points:

- Use a fresh cryptographically random nonce per response.
- `strict-dynamic` lets trusted nonced scripts load dependencies; modern browsers
  ignore host allowlists in that mode.
- Avoid `unsafe-inline`, `unsafe-eval`, wildcards, `data:`, `blob:`, and broad
  CDN allowlists with JSONP/user content.
- `default-src` does **not** cover `form-action`, `base-uri`, `frame-ancestors`,
  or `sandbox`; set them explicitly.
- `form-action 'none'` (or `'self'` if needed) prevents form hijacking and
  credential exfiltration.
- `base-uri 'none'` prevents `<base>` injection; `object-src 'none'` blocks
  plugin/object gadgets.
- Use enforced CSP, not Report-Only. Multiple policies intersect; validate
  syntax (missing colon/semicolon can disable rules).
- CSP is a mitigation, not a substitute for output encoding.

## 5. Response headers, content types, caches

- Send correct `Content-Type` with charset; `X-Content-Type-Options: nosniff`.
- Set `Content-Disposition: attachment` for untrusted downloads when appropriate;
  do not let users choose `text/html` rendering or `inline` content type for
  uploads.
- Prevent header injection: strip/reject CR/LF in values placed into headers
  (including bare LF, which Firefox accepts over HTTP/1.1).
- Do not let users control response headers via cloud storage overrides
  (`response-content-type`, `response-content-disposition`, `response-*`) unless
  signed/validated; beware cache keys excluding override params.
- Be careful with cache headers and `No-Vary-Search`; a cached response with
  reflected data can become stored XSS.
- Avoid `Link` header injection into CSS/XSLT; restrict user-controlled headers.
- Add `Referrer-Policy` (e.g., `no-referrer`/`strict-origin`) to limit leakage
  via dangling markup/meta referrer.
- Consider Trusted Types (`require-trusted-types-for 'script'`) to enforce safe
  DOM sinks.

## 6. Framework and template guidance

- **React**: uses escaping by default; avoid `dangerouslySetInnerHTML`, validate
  href/src protocols, sanitize if raw HTML is required.
- **Angular**: avoid `bypassSecurityTrustHtml`; use built-in sanitizer and
  static templates; do not concatenate user input into templates.
- **Vue**: avoid `v-html` with user input; use interpolation.
- **AngularJS**: legacy framework with sandbox escapes/CSP bypasses — upgrade or
  retire; never insert untrusted input into templates.
- **Server templates**: use auto-escaping engines (Jinja, Twig, React) and
  context-aware escaping; never concatenate user input into template source.
- **Markdown/rich text**: sanitize rendered HTML with a strict allowlist; beware
  link protocols, raw HTML, and parser differences.

## 7. Cookies and session hardening

- Set `HttpOnly`, `Secure`, `SameSite` (Lax/Strict) on session cookies.
- Use `__Host-`/`__Secure-` prefixes where applicable, and normalize cookie names
  consistently server-side; beware browser/server parsing discrepancies.
- XSS can still act as the user inside the origin even with HttpOnly cookies, so
  XSS prevention remains primary.

## 8. Code review / remediation checklist

- Find all user-controlled data and trace to every output/sink.
- Check output encoding at the point of output, not only input.
- Flag `innerHTML`, `document.write`, `eval`, `location`, `href/src`, jQuery
  HTML sinks, template concatenation, `dangerouslySetInnerHTML`, `v-html`,
  `bypassSecurityTrustHtml`.
- Check client-side DOM sources/sinks and `postMessage` handlers.
- Check API/JSON responses, file uploads, response headers, cache behavior.
- Verify CSP is enforced and includes `form-action`/`base-uri`/`object-src`.
- Test fixes in a real browser with harmless payloads (`alert(document.domain)`
  or DOM mutation) using `bctl`.
- When reviewing a finding, explain source -> sink -> fix with a concrete
  encoded example.
