---
title: Steel browser anti-detect injection
type: concept
tags: [steel, anti-detect, monkey-patching, worker, cdp, stealth, mermaid]
created: 2026-12-25
updated: 2026-12-25
sources: []
---

# Steel browser anti-detect injection

Observed on 2026-12-25 while debugging the Cloudflare challenge on
[[itch-io]]. The remote Steel Chrome injects an obfuscated anti-detection
script that replaces native browser APIs in normal `http(s)` documents. These
patches are themselves detectable via `Function.prototype.toString` and error
stacks; see [[cloudflare-turnstile-challenge]].

## Observed hooks

Scanning standard prototypes on patched pages (with
`Function.prototype.toString.call(fn).includes("[native code]")`) found:

| Path | State | Notes |
|---|---|---|
| `window.Worker` | non-native wrapper | main cause of blob-worker breakage |
| `HTMLCanvasElement.prototype.getContext` | non-native wrapper | WebGL/canvas anti-detect wrapper |
| `OffscreenCanvas.prototype.getContext` | non-native wrapper | WebGL spoof for offscreen canvases |
| `window.frameElement` getter | non-native getter | observed with `configurable: false` on an already-loaded page |
| `Worker.prototype.constructor` | points at wrapper | becomes native again when `window.Worker` is replaced |

Other standard APIs scanned (Navigator, Screen, DOM, WebGL, Audio, Crypto,
fetch/XHR/WebSocket, storage, etc.) appeared native in the scan, but this is
not an exhaustive proof: the injection may patch more in contexts not scanned.

## Worker wrapper

`Worker.toString()` on a patched page is an obfuscated function. Intercepting
`URL.createObjectURL` and `Blob` from a page init script captured the exact
preamble it prepends to every Worker:

```js
console.debug = function() {}; self.console.debug = function() {};
console.log = function() {}; self.console.log = function() {};
const origHardwareConcurrency = navigator.hardwareConcurrency;
const origDeviceMemory = navigator.deviceMemory || 8;
delete navigator.hardwareConcurrency;
delete navigator.deviceMemory;
const origGetOwnPropertyNames = Object.getOwnPropertyNames;
Object.getOwnPropertyNames = function(obj) {
  const props = origGetOwnPropertyNames(obj);
  if (obj === navigator) {
    return props.filter(prop => prop !== "hardwareConcurrency" && prop !== "deviceMemory");
  }
  return props;
};
Object.defineProperties(navigator, {
  hardwareConcurrency: { value: 8, enumerable: false, configurable: false, writable: false },
  deviceMemory: { value: 8, enumerable: false, configurable: false, writable: false }
});
// OffscreenCanvas.getContext(...webgl...) -> spoofs:
// VENDOR / UNMASKED_VENDOR_WEBGL = "Google Inc. (NVIDIA)"
// RENDERER / UNMASKED_RENDERER_WEBGL =
//   "ANGLE (NVIDIA, NVIDIA GeForce GTX 1070 Direct3D11 vs_5_0 ps_5_0, D3D11)"
const originalHasOwnProperty = Object.prototype.hasOwnProperty;
Object.prototype.hasOwnProperty = function(prop) {
  if (prop === "Runtime" || prop === "DevtoolsProtocol" ||
      prop === "runtimeEvaluate" || prop.toString().includes("CDP")) {
    return false;
  }
  return originalHasOwnProperty.call(this, prop);
};
importScripts("blob:https://itch.io/<original-worker-blob>");
```

### How the wrapper breaks blob Workers

```mermaid
flowchart TD
    A["Page calls new Worker(blobURL)"] --> B["Steel wrapper receives URL"]
    B --> C["new Blob([anti-detect preamble, 'importScripts(' + originalURL + ')'])"]
    C --> D["URL.createObjectURL(wrapperBlob)"]
    D --> E["native Worker(wrapperBlobURL)"]
    E --> F["preamble runs, then importScripts(originalURL)"]
    F --> G{"script-src allows blob:?"}
    G -->|no| H["CSP violation; worker fails"]
    G -->|yes| I["original worker code runs after preamble"]
```

For the Cloudflare challenge on itch.io, the page CSP has `worker-src blob:`
but its `script-src` lacks `blob:`. The wrapper's inner `importScripts(blob:...)`
is therefore blocked, producing the observed
`Loading the script 'blob:https://itch.io/...' violates ... script-src` error.
For the Turnstile iframe, its own `worker-src blob:` / `script-src` behaves the
same way.

## Where the injection comes from (unknown source)

- The installed `Steel Recording Extension` content script
  (`chrome-extension://gdadmfkalgpijbkliaglpbhmlcjpamia/dist/inject.js`,
  ~441 KB) is rrweb session recording code. It contains `Worker` references for
  rrweb's canvas snapshot wrapper, but **not** the anti-detect preamble above
  (no `hardwareConcurrency`, no `DevtoolsProtocol`, no `importScripts`).
- The anti-detect wrapper is obfuscated (`_0x...` string decoder,
  `_0x28f974`/`_0x561dfa` names) and modifies main-world globals. It is likely
  injected by the Steel backend via CDP `Page.addScriptToEvaluateOnNewDocument`
  on controlled page targets, but its exact injection channel and script
  identifier were not located in `Debugger.scriptParsed` captures.
- Injection was observed on some normal pages (itch.io tabs, GitHub,
  raw.githubusercontent.com) and not on others (clean about:blank popups,
  example.com, and a `challenges.cloudflare.com` JS document) during the same
  session. The trigger condition is not fully understood; do not assume a
  domain allow/deny list without re-testing.

## Clean realm escape (about:blank popups)

About:blank windows opened via `window.open()` from a patched page were found
to have **native** `Worker`, canvas/offscreen `getContext`, and `frameElement`
getters. This makes them useful as a source of pristine references:

- `steelpop` — about:blank popup opened from itch.io; later contaminated by
  probe hooks that wrapped `Worker.prototype.postMessage` in its realm.
- `cleanitch` — clean about:blank popup opened from itch.io; used as the
  native-function source for main-page restoration.
- `cleancf` — clean about:blank popup opened from
  `https://challenges.cloudflare.com/...`; intended as the native-function
  source for the Turnstile iframe.
- Caveat: any JS you run in a popup that wraps standard prototypes (e.g.
  `Worker.prototype.postMessage`) contaminates that realm; create fresh named
  popups for clean tests.

```mermaid
flowchart LR
    P["Patched itch.io page"] -->|"window.open('', 'cleanitch')"| C["Clean about:blank popup (native APIs)"]
    C --> R["Copy Worker, getContext, OffscreenCanvas.getContext, frameElement"]
    R --> M["Main page: native flags true"]
    F["Turnstile iframe (sandbox allow-same-origin allow-scripts allow-popups)"] -->|"window.open('', 'cleancf')"| X["Blocked: sandboxed frame cannot navigate non-opener popup"]
    F -->|"window.open('about:blank', newName)"| Y["Returned null in tests (got:false)"]
```

Notes:

- The popups' `location.origin` read as `"null"` when inspected directly via
  CDP on the popup target, even though cross-window access to `.Worker` from
  the opener worked (indicating same-origin/opaque handling details that were
  not resolved).
- Inside the Turnstile iframe, the existing `cleancf` popup could not be
  opened because of the sandbox auxiliary-navigation restriction; creating a
  new popup also failed in the tested paths. See
  [[cloudflare-turnstile-next-steps]] for ideas to get a clean realm into the
  iframe.

## Main-page restoration script

This init script (installed with
`Page.addScriptToEvaluateOnNewDocument` and `runImmediately: true` on the page
target) successfully restored the main page's native hooks:

```js
(function () {
  if (window.top !== window) return;
  try {
    var w = window.open('', 'cleanitch');
    if (!w) return;
    var f = Function.prototype.toString;
    if (!f.call(w.Worker).includes('[native code]')) return;
    Object.defineProperty(window, 'Worker', { value: w.Worker, configurable: true, writable: true });
    Object.defineProperty(HTMLCanvasElement.prototype, 'getContext',
      Object.getOwnPropertyDescriptor(w.HTMLCanvasElement.prototype, 'getContext'));
    if (window.OffscreenCanvas) {
      Object.defineProperty(OffscreenCanvas.prototype, 'getContext',
        Object.getOwnPropertyDescriptor(w.OffscreenCanvas.prototype, 'getContext'));
    }
    var d = Object.getOwnPropertyDescriptor(w, 'frameElement');
    if (d) Object.defineProperty(window, 'frameElement', d);
  } catch (e) {}
})();
```

Verified after reload: `worker:true ctx:true off:true fe:true` via native
`Function.prototype.toString` checks. This alone did **not** solve the
Cloudflare challenge because the Turnstile iframe hooks remained patched.

## See also

- [[cloudflare-turnstile-challenge]] — how these hooks interacted with the
  Cloudflare challenge.
- [[cloudflare-turnstile-next-steps]] — planned experiments.
