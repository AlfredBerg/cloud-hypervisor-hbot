---
title: Cloudflare Turnstile managed challenge (itch.io)
type: synthesis
tags: [cloudflare, turnstile, bot-detection, headless-chrome, cdp, web-automation, mermaid]
created: 2026-12-25
updated: 2026-12-25
sources:
  - https://github.com/CircuitSavage/cloudflare-turnstile-reversed
  - https://nslsolver.com/blog/open-source-turnstile-solvers-2026
---

# Cloudflare Turnstile managed challenge (itch.io)

Detailed findings from investigating why `https://itch.io/` could not be loaded
through the `bctl` / Steel remote Chrome session on 2026-12-25. The challenge
never completed. The page is a synthesis of observed protocol behavior,
Steel-browser side effects, and reverse-engineering notes from
[[circuit-savage-turnstile-reversed]].

See also [[steel-browser-injection]] for the anti-detect hooks that turned out
to be the main local complication, and [[cloudflare-turnstile-next-steps]] for
the proposed continuation plan.

## Environment

- Remote Chrome via `bctl --session steel attach --cdp 192.168.50.11:9223`.
- `Browser.getVersion` reports `Chrome/156.0.8078.149` with
  `userAgent: HeadlessChrome/156.0.8078.149`.
- The page `navigator.userAgent` instead showed `Chrome/142.0.0.0` or
  `Chrome/145.0.0.0` (a Steel/bctl UA override), creating a UA/binary mismatch.
- `navigator.webdriver` is `false`; `navigator.plugins.length` is `0`.
- `navigator.hardwareConcurrency` is `32`; `navigator.deviceMemory` is `2`.
- WebGL was initially SwiftShader; after the built-in Steel adblocker was
  disabled the main page reported `ANGLE (AMD, AMD Radeon 860M Graphics
  (radeonsi krackan1 ACO), OpenGL 4.6)`. The Turnstile iframe still logged
  software-WebGL fallback warnings and `No available adapters`.
- Installed extensions: `Steel Recording Extension`
  (`gdadmfkalgpijbkliaglpbhmlcjpamia`, path `/app/api/extensions/recorder`) and
  Chromium PDF Viewer. Its `dist/inject.js` is rrweb session recording; it does
  **not** contain the anti-detect Worker wrapper.
- Built-in Steel adblocker was disabled by the user; this did not fix the
  challenge.

## Live challenge flow (observed)

```mermaid
sequenceDiagram
    participant B as Browser page (itch.io)
    participant E as itch.io / Cloudflare edge
    participant O as Orchestrate script
    participant A as Turnstile api.js (main page)
    participant F as Turnstile iframe (challenges.cloudflare.com)
    participant W as Worker blob shell

    B->>E: GET https://itch.io/?...
    E-->>B: 403 HTML, Cf-Mitigated: challenge, CSP header
    B->>E: GET /cdn-cgi/challenge-platform/h/g/orchestrate/chl_page/v1?ray=...
    E-->>B: 200 obfuscated JS (~776-809 KB)
    O->>E: POST /cdn-cgi/challenge-platform/h/g/fo/<path> (binary body)
    E-->>O: 200 text/plain (~178 KB) + cf-chl-gen header
    O->>A: load challenges.cloudflare.com/turnstile/v0/g/.../api.js
    A->>F: create iframe .../turnstile/f/av0/rch/<seg>/<sitekey>/...
    F-->>B: init, requestExtraParams, translationInit
    F-->>B: interactiveBegin
    loop heartbeat
        B->>F: postMessage {event: meow, seq: N}
        F->>B: postMessage {event: food, seq: N}
    end
    Note over F,W: Worker blob shell created but stayed idle<br/>in observed runs; no code posted to it
    O->>E: POST /cdn-cgi/challenge-platform/h/g/eb/<path>/managed
    E-->>O: 200 "ok"
    B->>E: retry after ~60-65s with __cf_chl_rt_tk
```

Key observed requests and responses:

- Challenge page response: `403`, `Server: cloudflare`,
  `Cf-Mitigated: challenge`, and the challenge-page CSP:
  `default-src 'none'; script-src 'nonce-...' 'unsafe-eval'
  https://challenges.cloudflare.com; script-src-attr 'none'; style-src
  'unsafe-inline'; img-src 'self' https://challenges.cloudflare.com;
  connect-src 'self' https://challenges.cloudflare.com; frame-src 'self'
  https://challenges.cloudflare.com blob:; child-src 'self'
  https://challenges.cloudflare.com blob:; worker-src blob:; form-action http:
  https:; base-uri 'self'`.
- Challenge page HTML contains hidden `cf-turnstile-response` input, hidden
  success message "Verification successful. Waiting for itch.io to respond",
  and `window._cf_chl_opt` with e.g. `cType: 'managed'`, `cRay`, `cITimeS`,
  `cH`, `cN`, plus UI strings.
- Orchestrate script:
  `/cdn-cgi/challenge-platform/h/g/orchestrate/chl_page/v1?ray=<ray>`, about
  776-809 KB minified/obfuscated. It uses a base64 + rolling-XOR string decoder
  (observed initial key `11237` / `0x2be5`; helper name `e0` in one capture).
- Challenge-page XHRs:
  - POST `/cdn-cgi/challenge-platform/h/g/fo/<quoted-path>` with a binary body;
    response `200 text/plain` (~178 KB ASCII) carrying a `cf-chl-gen` header.
  - POST `/cdn-cgi/challenge-platform/h/g/eb/<quoted-path>/managed` with a
    short ASCII body (`U005...` in one capture); response body `ok`.
- Turnstile API:
  `https://challenges.cloudflare.com/turnstile/v0/g/17ee31ac63b7/api.js?onload=...&render=explicit`
  (~90 KB).
- Turnstile iframe:
  `https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/turnstile/f/av0/rch/<seg>/0x4AAAAAAADnPIDROrmt1Wwj/light/fbE/new/normal?lang=auto&cpfb=...`
  (~844 KB HTML document titled `Checking your Browser…`, empty body, one
  inline ~808 KB obfuscated script, and `window._cf_chl_opt` with ~77 keys).
- Turnstile iframe CSP (separate from the page CSP):
  `default-src 'none'; script-src 'nonce-...' 'unsafe-eval'; script-src-attr
  'none'; worker-src blob:; style-src 'unsafe-inline'; img-src 'self';
  connect-src 'self' data: https://hagen.challenges.cloudflare.com
  https://brunhild.challenges.cloudflare.com
  https://*.alg13.dnstest.challenges.cloudflare.com
  https://*.mldsa44.dnstest.challenges.cloudflare.com https://dnstest.dev
  https://ca2.cloudflarecaptcha.com https://ca1.cloudflarecaptcha.com;
  frame-src 'self' blob:; child-src 'self' blob:; form-action 'none';
  base-uri 'self'; trusted-types <hash> default; require-trusted-types-for
  'script'`.
- The Turnstile iframe element in the main page was observed with
  `sandbox="allow-same-origin allow-scripts allow-popups"` (not
  `allow-popups-to-escape-sandbox`).

### postMessage protocol between page and Turnstile iframe

Messages observed from the iframe to the parent:

- `{source:"cloudflare-challenge", widgetId, event:"init", mode:"managed", nextRcV}`
- `{source:"cloudflare-challenge", widgetId, event:"requestExtraParams"}`
- `{source:"cloudflare-challenge", widgetId, event:"translationInit", displayLanguage, displayRtl, translationData}`
- `{source:"cloudflare-challenge", widgetId, event:"interactiveBegin"}`
- `{source:"cloudflare-challenge", widgetId, event:"food", seq:N}`

Messages observed from the parent to the iframe:

- `{source:"cloudflare-challenge", widgetId, event:"meow", seq:N}`

The iframe's inline script handler checks `event.data.source === "cloudflare-challenge"`,
`event.event === "meow"` and the widgetId, then calls
`window.parent.postMessage({source:"cloudflare-challenge", widgetId, event:"food", seq}, "*")`.
Observed heartbeat sequence reached `seq` 89 through 116 over ~25 s; multiple
`food` messages in the 14-28 range were seen from `seq` 1 in another run.
The iframe also defines a `reloadRequest` postMessage path.

### Worker shell behavior

Both the challenge page and the Turnstile iframe create `blob:` Workers whose
server-visible script is a small (~460-byte) shell:

```js
var _policy = null;
if (self.trustedTypes) try {
  _policy = self.trustedTypes.createPolicy('...', { createScript: s => s });
} catch (e) { self.postMessage({...: e.message}); }
onmessage = function (e) {
  e.isTrusted && '' === e.origin && null === e.source &&
    eval(_policy ? _policy.createScript(e.data) : e.data);
};
```

Observed behavior:

- The iframe worker `blob:https://challenges.cloudflare.com/...` was created
  and present as a target, but `self.__in` / `self.__out` remained empty, no
  evaled challenge globals appeared, and `Debugger.pause` found no running
  challenge code. The worker is a generic eval shell waiting for code via
  `postMessage`.
- This shell is security-checked: it only evals messages where
  `isTrusted === true`, `origin === ''`, and `source === null`.
- The challenge script also creates very small blob workers (e.g. 13-byte
  `"you"==="bot"` in earlier captures before native Worker restoration).

## CSP / worker failure chain

Important: Steel injects a replacement `window.Worker` (see
[[steel-browser-injection]]). That wrapper turns any Worker into a new Blob
containing an anti-detect preamble plus `importScripts(originalBlobUrl)`.

```mermaid
flowchart TD
    A["Challenge page CSP: script-src nonce/unsafe-eval/challenges.cloudflare.com; worker-src blob:"] --> B["Steel-injected window.Worker wrapper"]
    B --> C["new Blob: anti-detect preamble + importScripts(original blob URL)"]
    C --> D["Worker created from blob URL: allowed by worker-src blob:"]
    D --> E["Worker's importScripts(blob URL) checked against script-src"]
    E --> F["CSP violation: Loading script blob:... violates script-src"]
    F --> G["Cloudflare Turnstile catches NetworkError; challenge fails"]
    G --> H["Page.setBypassCSP on page and OOPIF target"]
    H --> I["Worker loads and challenge advances to Verifying you are human"]
    I --> J["Still retries after ~60-65s; iframe hooks remain patched"]
```

Observed console errors before CSP bypass:

- `Loading the script 'blob:https://itch.io/...' violates the following Content
  Security Policy directive: "script-src 'nonce-...' 'unsafe-eval'
  https://challenges.cloudflare.com"."`
- `[Cloudflare Turnstile] Unexpected error caught: Uncaught NetworkError:
  Failed to execute 'importScripts' on 'WorkerGlobalScope': The script at
  'blob:...' failed to load.`
- One early capture also hit
  `net::ERR_INVALID_CHUNKED_ENCODING` loading
  `/cdn-cgi/challenge-platform/.../orchestrate/chl_page/v1`.

`Page.setBypassCSP` on the page target alone did not cover the cross-origin
OOPIF. Applying it to the iframe target via `Target.setAutoAttach`
(`autoAttach: true`, `waitForDebuggerOnStart: true`, `flatten: true`) before
`Runtime.runIfWaitingForDebugger` removed the CSP error and let the worker load,
but the challenge still looped.

## Steel anti-detect hooks and restoration results

Scanning standard objects on a patched page found these Steel-injected
non-native functions (see [[steel-browser-injection]]):

- `window.Worker` (wrapped; `Function.prototype.toString` returns JS source, not
  `[native code]`)
- `HTMLCanvasElement.prototype.getContext`
- `OffscreenCanvas.prototype.getContext`
- `window.frameElement` getter (on one already-loaded patched page its descriptor
  was `configurable: false`)

Main-page restoration via `Page.addScriptToEvaluateOnNewDocument` with
`runImmediately: true` used a clean about:blank popup (`cleanitch`, opened from
an itch.io page) as a same-origin source of native functions:

```js
const w = window.open('', 'cleanitch'); // clean about:blank realm
Object.defineProperty(window, 'Worker', { value: w.Worker, ... });
Object.defineProperty(HTMLCanvasElement.prototype, 'getContext',
  Object.getOwnPropertyDescriptor(w.HTMLCanvasElement.prototype, 'getContext'));
Object.defineProperty(OffscreenCanvas.prototype, 'getContext',
  Object.getOwnPropertyDescriptor(w.OffscreenCanvas.prototype, 'getContext'));
// frameElement getter also copied where possible
```

Result: on the final document, `Function.prototype.toString.call(...)` reported
`[native code]` for `Worker`, `HTMLCanvasElement.getContext`,
`OffscreenCanvas.getContext`, and `frameElement` (`worker:true ctx:true off:true
fe:true`). However the Turnstile iframe still had patched hooks
(`worker:false ctx:false off:false`) and the challenge still failed.

Why the iframe could not be restored with the same trick:

- Turnstile iframe origin is `https://challenges.cloudflare.com`; the clean
  `cleanitch` popup is itch.io-origin, so it is cross-origin to the iframe.
- A second clean popup `cleancf` was opened from a
  `challenges.cloudflare.com` tab and verified to have native functions.
- Inside the Turnstile iframe, `window.open('', 'cleancf')` failed with
  `{ok:false, why:'nopopup'}`. Console reason:
  `Unsafe attempt to initiate navigation for frame with URL 'about:blank' from
  frame with URL 'about:blank'. The frame attempting navigation is sandboxed
  and is trying to navigate a popup, but is not the popup's opener and is not
  set to propagate sandboxing to popups.`
- Creating a brand-new `about:blank` popup from inside the iframe also returned
  `null` (`{got:false}`) both via `Runtime.evaluate` with `userGesture: true`
  and after a CDP mouse click at the iframe's box-model center. The iframe
  sandbox includes `allow-same-origin allow-scripts allow-popups`, but not
  `allow-popups-to-escape-sandbox`.

## Headless and automated-browser signals

- `HeadlessChrome/156` in `Browser.getVersion` vs `Chrome/145` in
  `navigator.userAgent` (version mismatch).
- `navigator.plugins.length === 0`; `navigator.webdriver === false`.
- `navigator.hardwareConcurrency === 32`, `navigator.deviceMemory === 2`.
- WebGL is software/SwiftShader in some contexts; iframe logs
  `Automatic fallback to software WebGL has been deprecated` and
  `No available adapters`.
- CDP automation is attached (`bctl` daemon and probe sessions use
  `Runtime.enable`, `Page.enable`, `Network.enable`, etc.); protocol-level
  leaks such as `Runtime.enable` are documented detection vectors.
- Steel's anti-detect hooks are themselves detectable by native-function
  checks (`Function.prototype.toString` / error stacks); see
  [[circuit-savage-turnstile-reversed]].

## Reverse-engineering notes (CircuitSavage repo)

The repository
[CircuitSavage/cloudflare-turnstile-reversed](https://github.com/CircuitSavage/cloudflare-turnstile-reversed)
summarizes Turnstile internals from a captured bundle and cites sources. Key
points, plus a discrepancy note:

- Turnstile is a signal-collection harness, not just a puzzle: proof-of-work,
  proof-of-space, API probing, browser-quirk and human-behavior signals.
- Fingerprint surface documented: behavioral/interaction (`isTrusted`,
  `keydown`/`mousemove`/`touchstart`, timing), automation tells
  (`navigator.webdriver`, `window.chrome`, permissions inconsistency,
  `plugins.length === 0`, empty languages, `HeadlessChrome` UA, `cdc_*`
  globals, function-hook detection via `Function.prototype.toString` and error
  stacks), canvas/WebGL, audio, device/navigator coherence
  (`hardwareConcurrency`, `deviceMemory`, UA-CH vs UA vs platform), network
  (TLS/JA3/JA4, HTTP/2 fingerprint, IP/ASN reputation), proof-of-work, and
  server-side token validation.
- Their docs quote loader code:
  - native check:
    `function ma(e){return Function.toString.call(e).indexOf("[native code]")!==-1}`
  - trusted-interaction gate:
    `var c=function(s){s.isTrusted&&(U.add(i),t(i))};`
    with capture listeners for `keydown`, `mousemove`, `touchstart`
  - stack + timing telemetry: `new Error().stack` plus elapsed time
  - endpoint builder:
    `"/cdn-cgi/challenge-platform/".concat(v,"turnstile/f/av0/rch")...`
- Token: `cf-turnstile-response` is single-use, hostname-bound, ~300 s TTL,
  and validated server-side via `siteverify` (secret + response + optional
  remoteip); error codes include `timeout-or-duplicate`.
- **Discrepancy to keep in mind:** our captured loader
  `turnstile/v0/g/17ee31ac63b7/api.js` (~90 KB) contains the same native-check
  expression only inside `function ja(e){...}` used by a Babel
  `_wrapNativeSuper` helper (`Er`), not visibly as the `ma()` bot-detection
  call described in the repo's captured `turnstile/v0/b/<hash>/api.js`
  (~84 KB). Bundle versions/paths differ; do not assume identical detection
  logic without re-capturing the matching bundle.

## Open-source bypass options researched (no paid services)

Source: [18 Open-Source Cloudflare Turnstile Solvers Compared (2026)](https://nslsolver.com/blog/open-source-turnstile-solvers-2026).

- **Stealth / patched browser automation**
  - `patchright` — patched Playwright removing the `Runtime.enable` leak
    (Apache-2.0).
  - `rebrowser-patches` / `rebrowser-puppeteer` / `rebrowser-playwright`.
  - `Camoufox` — anti-detect Firefox build driven by Playwright (MPL-2.0).
  - `nodriver` / `zendriver` — CDP-driven Chrome, no WebDriver.
  - `SeleniumBase` UC Mode / CDP Mode (has `sb.solve_captcha()`).
  - `DrissionPage` (non-commercial licence), `Botasaurus`,
    `undetected-chromedriver`.
- **Self-hosted solver servers**
  - `CloudflareBypassForScraping` (sarperavci) — actively maintained, Brave
    browser pool, `/cookies` and `/turnstile` endpoints:
    <https://github.com/sarperavci/CloudflareBypassForScraping>.
  - `Theyka/Turnstile-Solver` — patchright/Camoufox local API, CC BY-NC 4.0:
    <https://github.com/Theyka/Turnstile-Solver>.
  - `Byparr` — FlareSolverr-compatible `/v1` server.
  - `FlareSolverr` — README states its captcha solvers currently do not work.
  - `cf-clearance-scraper` — README says it will no longer receive updates.
  - GitHub topics: <https://github.com/topics/cloudflare-turnstile-bypass>,
    <https://github.com/topics/turnstile-solver>.
- **HTTP-only clients**
  - `curl_cffi` — impersonates browser TLS/JA3 and HTTP/2 fingerprints; still
    needs a valid `cf_clearance` cookie.
  - `cloudscraper` — only handles older JS challenges; current managed
    challenges return `403` with `cf-mitigated: challenge`.

Article takeaways:

- No open-source project clears every Turnstile widget/challenge; all
  browser-based options are scored like any other browser.
- Headless mode, missing display/GPU, datacenter IP reputation, and CDP
  protocol leaks are the main failure causes.
- `cf_clearance` is bound to the User-Agent and IP that earned it; replay with
  the same UA and IP (and a matching TLS fingerprint, e.g. `curl_cffi`).
- A token (`cf-turnstile-response`) differs from a clearance cookie; tokens
  expire after ~300 seconds and are single-use.

## See also

- [[itch-io]] — access attempts and the `html.itch.zone` workaround.
- [[steel-browser-injection]] — observed Steel hooks and clean-popup trick.
- [[circuit-savage-turnstile-reversed]] — source summary of the repo.
- [[cloudflare-turnstile-next-steps]] — prioritized continuation plan.
