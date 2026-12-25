---
title: Cloudflare Turnstile challenge — next steps
type: synthesis
tags: [cloudflare, turnstile, next-steps, debugging, steel, cdp, mermaid]
created: 2026-12-25
updated: 2026-12-25
sources: []
---

# Cloudflare Turnstile challenge — next steps

Prioritized continuation plan after the 2026-12-25 investigation documented in
[[cloudflare-turnstile-challenge]] and [[steel-browser-injection]]. Current
state: main-page Steel hooks can be restored to native; the Turnstile iframe
still has patched hooks, the challenge iframe worker stays idle / receives no
eval code, and the page retries after ~60-65 s with `__cf_chl_rt_tk`.

## Decision flow

```mermaid
flowchart TD
    S["Current: challenge loops after ~60-65s"] --> Q{"Are Turnstile iframe hooks native?"}
    Q -->|"No (current)"| A["Restore native hooks in challenges.cloudflare.com iframe"]
    Q -->|"Yes"| W["Capture challenge worker messages and see next failure"]
    A --> A1["Modify iframe sandbox via CDP DOM"]
    A --> A2["Get a real user activation inside iframe and open clean about:blank popup"]
    A --> A3["Intercept iframe HTML / inject before Steel scripts"]
    A --> A4["Fallback: patch Function.prototype.toString to report native"]
    W --> H{"Challenge passes?"}
    H -->|"No"| F["Remove headless / UA mismatch / WebGL tells"]
    H -->|"Yes"| D["Document solution and replay cf_clearance with same UA/IP"]
    F --> G["Try clean headed Chrome or patchright/Camoufox"]
```

## Priority 1 — restore native hooks in the Turnstile iframe

The iframe's `Worker`, `HTMLCanvasElement.prototype.getContext`, and
`OffscreenCanvas.prototype.getContext` remain Steel wrappers, so Cloudflare's
native-function checks can detect them. The existing sandbox is
`allow-same-origin allow-scripts allow-popups` (without
`allow-popups-to-escape-sandbox`), and `window.open('', 'cleancf')` from inside
the iframe fails. Experiments to try, in order:

1. **Change the iframe sandbox with CDP before its worker/fingerprint stage.**
   - On the main page target, `DOM.enable`, `DOM.getDocument` with
     `depth: -1, pierce: true`; find the `IFRAME` node whose `src` contains
     `challenges.cloudflare.com` (it is inside a closed shadow root, but
     `pierce: true` exposes it).
   - Try `DOM.setAttributeValue` to:
     - add `allow-popups-to-escape-sandbox` to the `sandbox` attribute, or
     - remove the `sandbox` attribute entirely.
   - Note: changing sandbox may reload/navigate the iframe; check whether the
     current document stays alive or a new iframe target appears, then
     re-inject restoration.
   - Re-test `window.open('', 'cleancf')` from the iframe session and copy
     native functions if it succeeds.
2. **Create a clean about:blank popup from inside the iframe using a truly
   trusted activation.**
   - We tried `Runtime.evaluate(..., userGesture: true)` and one CDP
     `Input.dispatchMouseEvent` click at the iframe's box-model center; both
     returned `window.open(...) === null`.
   - Verify whether the click actually landed in the iframe document (add a
     temporary capturing `click`/`mousedown` listener via CDP in the iframe
     and check `navigator.userActivation.isActive` / `hasBeenActive`).
   - Try clicking the visible "Verify you are human" button on the main page,
     then immediately evaluating inside the iframe; check
     `navigator.userActivation` in both contexts.
3. **Inject restoration into the iframe before its inline script runs.**
   - When `Target.attachedToTarget` fires for the iframe target with
     `waitingForDebugger: true`, capture its URL/state immediately. We saw the
     initial document look like `about:blank`/itch.io in one run and later
     commit to `challenges.cloudflare.com`.
   - Experiment with `Page.addScriptToEvaluateOnNewDocument({source,
     runImmediately: true})` on the iframe session and check whether it runs
     before the inline challenge script. Determine ordering relative to the
     Steel injection script.
   - Consider `Target.setAutoAttach` at the browser level before navigation so
     our handler runs before Steel's autoattach registration.
4. **Alternative clean-realm source inside the iframe.**
   - Try creating a child `iframe` inside the Turnstile iframe with
     `sandbox="allow-same-origin"` and `srcdoc` and test whether Steel's
     injection reaches it. (On a normal patched page this child was also
     patched, so this may fail, but verify in the iframe target.)
   - Try `window.open('about:blank')` after changing sandbox, then read
     `w.Worker` / `w.HTMLCanvasElement.prototype.getContext` immediately.
5. **Fallback: make `Function.prototype.toString` lie for the Steel hooks.**
   - In main page and iframe init scripts, wrap `Function.prototype.toString`
     so that the known Steel wrappers (`Worker`, canvas/offscreen
     `getContext`, `frameElement` getter, and the toString wrapper itself)
     return a string containing `[native code]`; delegate all other functions
     to the original.
   - Risk: `Function.prototype.toString` is itself now a JS wrapper and may be
     probed by hook detection or stack checks. Test whether challenge advances;
     if it does, keep looking for a cleaner way.

## Priority 2 — capture the challenge's runtime work

After iframe hooks are native:

1. Attach to the Turnstile iframe and its `blob:` worker targets; enable
   `Debugger` and `Runtime`/`Log`.
2. Wrap/observe messages *without permanently altering hooks* if possible; or
   inspect via `Debugger.pause` / breakpoints rather than monkey-patching.
3. Specifically capture:
   - the exact code posted to the worker shell (`e.data`), and any
     `postMessage` responses from it;
   - any network requests from the iframe to the CSP-allowed hosts
     (`hagen.challenges.cloudflare.com`, `brunhild...`, dnstest, ca1/ca2);
   - console errors or hidden debug logs (Turnstile uses
     `console.log`/`debug` with `font-size:0;color:transparent` styling; capture
     object arguments via `Runtime.getProperties`).
4. Capture whether `interactiveBegin` is followed by an iframe `success`/token
   event or by a failure/timeout. Check `cf-turnstile-response` input value and
   hidden "Verification successful. Waiting for itch.io to respond" visibility.
5. Use `Debugger.scriptParsed` / `Debugger.getScriptSource` on worker targets
   to inspect evaled code once messages are being delivered.

## Priority 3 — remove headless and automation tells

Cloudflare scores the whole environment; hook restoration alone may not pass.

1. Run a **headed** Chrome under Xvfb or a real display, or use a stealth
   distribution (patchright, Camoufox), instead of the `HeadlessChrome/156`
   binary.
2. Align User-Agent with the actual browser version. Current setup:
   `Browser.getVersion` says Chrome/156 `HeadlessChrome`, while
   `navigator.userAgent` says Chrome/145 (earlier Chrome/142) due to a Steel
   UA override. Remove or match the override.
3. Check coherence of:
   - `navigator.plugins.length` (currently 0; headless tell),
   - `navigator.languages`,
   - `navigator.userAgentData` / Client Hints vs UA vs `navigator.platform`,
   - `navigator.hardwareConcurrency` (32) and `navigator.deviceMemory` (2),
   - `window.chrome`, permissions API,
   - WebGL vendor/renderer (SwiftShader fallback warnings in iframe).
4. Avoid JavaScript spoofing hooks that are themselves detectable via
   `Function.prototype.toString` / error stacks. Prefer real environment
   changes if possible.
5. Check for CDP protocol leaks: `Runtime.enable` and related domains. Prefer
   tools that patch these leaks (patchright / rebrowser-patches).

## Priority 4 — clean network/IP and rate-limit experiments

1. Repeated challenge loops produced `403`/`502` and one
   `ERR_INVALID_CHUNKED_ENCODING`; pause attempts and use a fresh browser
   context/profile before retrying.
2. If possible, test from a clean residential/mobile egress IP rather than the
   current datacenter IP; compare challenge outcome.
3. Once a `cf_clearance` cookie is obtained, replay it with the same UA, IP and
   a matching TLS fingerprint (e.g. `curl_cffi`) from the client that earned it.
4. Remember `cf-turnstile-response` tokens are single-use and ~300 s TTL;
   `cf_clearance` is bound to UA + IP.

## Priority 5 — alternative solver stack / fallback

1. Try an open-source solver/browser in a separate clean environment:
   `CloudflareBypassForScraping` (`/cookies`, `/turnstile`), `patchright`,
   `Camoufox`, `SeleniumBase CDP Mode`, or `Byparr`. Compare its console
   behavior against Steel's patched Chrome.
2. Investigate whether Steel exposes a setting to disable stealth/anti-detect
   injection or recording (the user already disabled the adblocker; the hook
   injection appears separate from the `Steel Recording Extension` rrweb
   script).
3. For the immediate goal of playing games, confirm `html.itch.zone` direct
   game URLs still work (they bypass the challenge); keep that as a fallback,
   not a challenge solution.

## Suggested instrumentation checklist

- [ ] Record main page and iframe `Function.prototype.toString` native flags
      before/after each change.
- [ ] Record `Target.getTargets` timeline: iframe URL commit, worker creation.
- [ ] Capture Turnstile iframe console objects (full messages, not just
      `[object Object]`).
- [ ] Capture worker `e.data` and worker responses.
- [ ] Record exact retry time and URL (`__cf_chl_rt_tk`).
- [ ] Check `navigator.userActivation` inside the iframe after real clicks.
- [ ] Verify whether iframe sandbox modification reloads the iframe.
- [ ] After any success, capture `cf_clearance` and test replay with same UA/IP.

## See also

- [[cloudflare-turnstile-challenge]]
- [[steel-browser-injection]]
- [[circuit-savage-turnstile-reversed]]
- [[itch-io]]
