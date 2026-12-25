# Wiki Log

Append-only chronology. Newest entries go at the bottom.

Format: `## [YYYY-MM-DD] ingest|query|lint | Short description`

## [2026-12-25] query | Documented Cloudflare Turnstile issue blocking itch.io

Created [[cloudflare-turnstile-challenge]] and [[itch-io]] from the itch.io access
session: challenge loops, CSP `blob:`/`importScripts` worker errors, headless
Chrome 156 + CDP `Runtime.enable` signals, OOPIF `Page.setBypassCSP` experiment,
adblocker-off retest, `html.itch.zone` workaround, and open-source solver options.

## [2026-12-25] query | Turnstile challenge internals, Steel hook findings, and next steps

Expanded [[cloudflare-turnstile-challenge]] with the live request and
postMessage protocol, worker-shell behavior, and CSP failure chain. Created
[[steel-browser-injection]] (Steel anti-detect hooks + clean about:blank
realm escape), [[circuit-savage-turnstile-reversed]] (source summary),
[[cloudflare-turnstile-next-steps]] (prioritized plan), and added Mermaid
diagrams across the pages. Updated [[itch-io]] cross-references and
`index.md`.

## [2026-12-25] lint | Reorganized Cloudflare pages into wiki/captcha/cloudflare

Moved [[cloudflare-turnstile-challenge]], [[cloudflare-turnstile-next-steps]],
[[steel-browser-injection]], [[circuit-savage-turnstile-reversed]], and
[[itch-io]] from `wiki/` into `wiki/captcha/cloudflare/`.
