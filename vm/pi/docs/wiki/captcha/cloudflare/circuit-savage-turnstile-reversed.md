---
title: "CircuitSavage/cloudflare-turnstile-reversed"
type: source
tags: [cloudflare, turnstile, reverse-engineering, fingerprinting, source-summary, mermaid]
created: 2026-12-25
updated: 2026-12-25
sources:
  - https://github.com/CircuitSavage/cloudflare-turnstile-reversed
---

# CircuitSavage/cloudflare-turnstile-reversed

Source summary of the GitHub repository
[CircuitSavage/cloudflare-turnstile-reversed](https://github.com/CircuitSavage/cloudflare-turnstile-reversed)
(read 2026-12-25). The repo describes itself as "a sourced teardown of how
Cloudflare Turnstile fingerprints and scores browsers, plus a live capture
tool." README and these docs were read:

- `README.md`
- `docs/01-challenge-flow.md`
- `docs/03-fingerprinting.md`
- `docs/04-loader-internals.md`
- `docs/fingerprinting/` directory index (individual deep-dive files listed
  but not all read)

## Architecture and flow

```mermaid
flowchart TD
    P["Customer page"] --> L["Turnstile loader api.js"]
    L --> B["Versioned bundle /turnstile/v0/b/<hash>/api.js"]
    B --> R["Runtime challenge-platform payload"]
    R --> C["Signal collection: behavioral + fingerprints + PoW/PoS"]
    C -->|"POST (observed elsewhere)"| E["/cdn-cgi/challenge-platform/.../turnstile/f/av0/rch/..."]
    E --> T["cf-turnstile-response token"]
    T --> S["siteverify: secret + response + optional remoteip"]
    S --> V{"success / error-codes"}
```

The repo's observed flow: loader -> versioned bundle -> POST to
`.../cdn-cgi/challenge-platform/h/b/turnstile/f/av0/rch/<seg>/<sitekey>`.
Collected signals plus proof-of-work/proof-of-space output are assembled and
posted to that endpoint; the result is `cf-turnstile-response`, validated
server-side at `https://challenges.cloudflare.com/turnstile/v0/siteverify`.
Tokens are single-use and short-lived (~300 s TTL).

## Fingerprinting surface

```mermaid
flowchart TD
    T["Turnstile scoring"] --> B["Behavioral / interaction"]
    T --> A["Automation tells"]
    T --> C["Canvas / WebGL / Audio"]
    T --> D["Device & navigator coherence"]
    T --> N["Network / IP reputation"]
    T --> W["Proof-of-work / proof-of-space"]

    B --> B1["Event.isTrusted gate on keydown, mousemove, touchstart"]
    B --> B2["Timing / dwell entropy"]
    A --> A1["navigator.webdriver, window.chrome, permissions"]
    A --> A2["plugins.length = 0, empty languages, HeadlessChrome UA"]
    A --> A3["cdc_* CDP globals"]
    A --> A4["Function.prototype.toString + Error.stack hook detection"]
    C --> C1["Canvas pixels, WebGL renderer/vendor, audio samples"]
    D --> D1["hardwareConcurrency, deviceMemory, UA-CH vs UA vs platform"]
    D --> D2["languages, screen, DPR, fonts, maxTouchPoints"]
    N --> N1["TLS/JA3/JA4, HTTP/2 fingerprint, IP/ASN reputation"]
    W --> W1["In-browser computational puzzles"]
```

Details from `docs/03-fingerprinting.md`:

- Behavioral/interaction: `Event.isTrusted` separates real input from synthetic
  `dispatchEvent`; `mousemove`/`touchstart` listeners; timing/dwell regularity.
- Automation tells: `navigator.webdriver === true` under automation flags,
  missing `window.chrome`, permissions inconsistency, zero plugins, empty
  languages, `HeadlessChrome` UA, `cdc_` globals, and function-hook detection
  via `Function.prototype.toString` and error stacks. "Any built-in function's
  source is a native function string ... a user-defined replacement returns the
  source text"; a spoofed getter/wrapper therefore exposes itself.
- Canvas/WebGL: canvas pixel hashing; `WEBGL_debug_renderer_info` vendor and
  renderer strings; SwiftShader/llvmpipe or a renderer inconsistent with the
  rest of the profile is a tell.
- Audio: `OfflineAudioContext` oscillator through a compressor, hash of
  samples.
- Device/navigator coherence: `hardwareConcurrency`, coarse `deviceMemory`
  bucket (2/4/8/16/32), `navigator.platform`, User-Agent Client Hints; values
  must agree with each other and HTTP headers.
- Network: JA3/JA4, HTTP/2 SETTINGS/priority/pseudo-header fingerprint, IP/ASN
  reputation (residential/mobile high trust vs datacenter low trust), bot
  score 1-99.
- Caveat in the doc: the deeper canvas/WebGL/audio probes were **not** in the
  loader bundle they captured; those load in the runtime challenge-platform
  payload, which a `3x000...` test sitekey does not fully serve.

## Loader bundle internals (their captured bundle)

From `docs/04-loader-internals.md`:

- Native-function / hook detection:
  ```js
  function ma(e){return Function.toString.call(e).indexOf("[native code]")!==-1}
  ```
- Trusted-interaction gate:
  ```js
  var c=function(s){s.isTrusted&&(U.add(i),t(i))};
  window.addEventListener("keydown",c,!0);
  window.addEventListener("mousemove",c,!0);
  window.addEventListener("touchstart",c,!0);
  ```
- Same `isTrusted` guard on inbound postMessages:
  `function Ko(e){return e.isTrusted&&zo(e.data)}`
- Stack + timing telemetry:
  `function ji(e,t){try{var r=new Error().stack; ... [e, Math.max(0,Math.floor(X()-t)), r, ...]`
- Challenge-platform endpoint builder:
  `"/cdn-cgi/challenge-platform/".concat(v,"turnstile/f/av0/rch")...`

## Discrepancy with our live capture

Our captured Turnstile loader on 2026-12-25 was
`https://challenges.cloudflare.com/turnstile/v0/g/17ee31ac63b7/api.js`
(~90 KB), while the repo's docs describe
`/turnstile/v0/b/<hash>/api.js` (~84 KB). In our captured file, the native
check expression appears inside:

```js
function ja(e){return Function.toString.call(e).indexOf("[native code]")!==-1}
```

and `ja` is used by `function Er(e)` (Babel's `_wrapNativeSuper` helper), not
visibly as a bot-detection `ma()` call. Treat the repo's bundle-specific
claims as version-dependent until the exact matching bundle is re-captured and
inspected. See [[cloudflare-turnstile-challenge]] for the live-flow evidence.

## Token & siteverify

From `docs/05-token-verification.md` (summary in README/docs index):

- `cf-turnstile-response` is single-use, hostname-bound, ~300 s TTL.
- Site backend posts `secret` + `response` (+ optional `remoteip`) to
  `https://challenges.cloudflare.com/turnstile/v0/siteverify`.
- Response fields: `success`, `challenge_ts`, `hostname`, `action`, `cdata`,
  `error-codes` (e.g. `timeout-or-duplicate` for a reused token).
- Therefore replaying a captured token fails; token forging is out of scope.

## See also

- [[cloudflare-turnstile-challenge]] — live observations on itch.io.
- [[steel-browser-injection]] — local anti-detect hooks that trigger the
  native-function detection surface.
- [[cloudflare-turnstile-next-steps]] — continuation plan.
