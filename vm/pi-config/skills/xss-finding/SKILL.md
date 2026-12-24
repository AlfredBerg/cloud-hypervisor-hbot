---
name: xss-finding
description: "Find and verify reflected, stored, and DOM-based XSS end-to-end: enumerate entry and exit points, inject markers, determine the reflection context, confirm execution, and report. Use when testing a web app or lab for cross-site scripting."
---

# XSS finding workflow

XSS is untrusted data reaching a context where it is parsed as HTML, JavaScript,
CSS, or a URL. Find the **entry point**, the **exit point/context**, and any
**validation/encoding** between them.

Related skills: `dom-xss-hunting`, `xss-context-payloads`, `xss-filter-evasion`,
`client-side-template-injection`, `csp-bypass`, `xss-exploitation`,
`xss-header-and-cache`, `xss-prevention`.

## 1. Map entry points

Test each kind separately; do not assume a parameter is safe because another one
is filtered.

- URL query parameters, path segments, hash/fragment
- Form fields, JSON bodies, multipart uploads, XML/SOAP bodies
- HTTP headers: `User-Agent`, `Referer`, `X-Forwarded-*`, custom headers, cookies
- Stored/profile data: comments, bios, display names, support tickets, orders,
  file names/metadata, search history, mutations that persist
- Out-of-band inputs: email contents, social feeds, webhooks, chat messages,
  imported files
- Client-side sources: `location.search/hash/href`, `document.referrer`,
  `window.name`, `document.cookie`, `localStorage/sessionStorage`,
  `postMessage`, `JSON.parse` of API responses, JSON/XML from `fetch`/XHR

## 2. Inject a unique marker

Use a short unique alphanumeric token such as `zzx9k2` in one entry point at a
time. Then determine where it goes:

- **Reflected**: appears in the immediate HTTP response
- **Stored**: persists and appears in a later response, possibly on another
  page, role, admin panel, audit log, or export
- **DOM**: not present in the raw server response; appears only after client-side
  JavaScript runs

Quick `bctl` checks:

```bash
bctl --session steel open 'https://target.example/?q=zzx9k2'
bctl --session steel eval 'document.documentElement.outerHTML.includes("zzx9k2")'
bctl --session steel eval 'document.body.innerText'
bctl --session steel text
bctl --session steel html
bctl --session steel console
bctl --session steel network
```

For DOM sources and sinks, run `scripts/scan_dom_xss.py` from the
`dom-xss-hunting` skill.

## 3. Identify the reflection context

For every reflection, inspect the live DOM and note the exact context:

- Between HTML tags (`<p>MARKER</p>`)
- Inside a quoted/unquoted tag attribute
- In a URL attribute (`href`, `src`, `action`, `formaction`, `data`)
- Inside a `<script>` string, template literal, JS expression, or JSON
- Inside `<select>`/`<option>`, `<textarea>`, `<title>`, `<style>`, comment
- Inside SVG/MathML or a client-side template (AngularJS, Vue, etc.)
- In a response header or file/JSON content type

Also note what the application transforms: encoded `<`/`>`/quotes, stripped
tags, escaped backslashes, added prefixes/suffixes, URL-encoding. Send the canary
`'"<>\` and compare what reaches the browser to infer the filter.

## 4. Choose and verify a payload

Load `xss-context-payloads` for the context table. Start with a harmless proof:

- HTML contexts: `<img src=x onerror=alert(document.domain)>` or
  `<script>alert(document.domain)</script>` when HTML is parsed normally
- Event/attribute contexts: `" autofocus onfocus=alert(document.domain) x="`
- `innerHTML`: `<img src=x onerror=alert(document.domain)>` (script tags inserted
  via `innerHTML` do not execute)
- `document.write`: normal HTML works; inside `<select>` break out first:
  `</select><img src=x onerror=alert(document.domain)>`

Verification:

```bash
bctl --session steel open 'https://target.example/?q=<url-encoded-payload>'
bctl --session steel console --clear
bctl --session steel eval 'document.body.innerText.includes("Congratulations")'
```

`bctl` auto-accepts dialogs and records them as console warnings. Chrome blocks
`alert()` in cross-origin iframes; use `print()` there. For automation, test a
DOM mutation payload first (`onerror=document.body.dataset.x=1`) and then swap in
`alert(document.domain)`.

If the payload is modified or blocked, move to `xss-filter-evasion`; if the
response is protected by CSP, move to `csp-bypass`; if the reflection is inside
an AngularJS/template expression, move to `client-side-template-injection`.

## 5. Stored and second-order XSS notes

- Test all **exit points** for data you can store: public page, profile,
  admin-only views, emails, notifications, logs, PDFs/exports, APIs, webhooks.
- Submit data in one role/session and view it in another role/session.
- Some fields are sanitized on input but decoded/re-rendered later (double
  decoding, markdown/HTML rendering, JSON APIs rendered via `innerHTML`).
- Check stored fields that are later used in attributes, URLs, JS strings, or
  `document.write`.

## 6. Non-obvious surfaces

- HTML injection via response headers: see `xss-header-and-cache`
- XSS through uploaded files or cloud storage response overrides
  (`response-content-type=text/html`)
- Cached reflected XSS via cache-key mismatches / `No-Vary-Search`
- CSP protégé pages: see `csp-bypass` and `xss-exploitation`
- Self-XSS is low impact unless it can be triggered from a crafted URL or
  cross-site request; still verify whether it is actually self-XSS.

## 7. Report

Include:

1. **Entry point** — URL/method/parameter/header/field and required session
2. **Exit point/context** — where and how the payload appears in the response/DOM
3. **Encoding/filter behavior** — what is blocked or transformed
4. **Payload** — exact request/URL, URL-encoded if needed
5. **Proof** — `alert(document.domain)` or `print()`, browser/console evidence,
   lab solved status
6. **Impact** — session theft, account actions, CSRF bypass, stored targeting
7. **Fix** — context-aware output encoding, safe DOM APIs, sanitization, CSP

## bctl reference

```bash
bctl --session steel open URL          # navigate and wait for load
bctl --session steel snapshot          # controls/links
bctl --session steel text              # visible text
bctl --session steel html              # rendered DOM
bctl --session steel eval 'JS'         # JS in page (awaits promises)
bctl --session steel console --clear   # dialogs, errors, logs
bctl --session steel network           # requests/responses metadata
```

Run `bctl` from the working directory whose `./.bctl` holds the session, or
reattach the session there. Do not use `curl`/`wget`/direct HTTP clients.
