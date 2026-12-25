# Wiki Index

Catalog of all pages in this wiki. The LLM updates this file on every ingest,
query, and lint pass.

## Overviews

_None yet._

## Sources

- [[circuit-savage-turnstile-reversed]] — Source summary of the Cloudflare Turnstile reverse-engineering repo: fingerprinting surface, loader internals, token/siteverify, and version caveats.

## Entities

- [[itch-io]] — Game hosting site; Cloudflare-blocked directly, but `html.itch.zone` serves playable HTML5 games.

## Concepts

- [[steel-browser-injection]] — Steel-injected anti-detect hooks (Worker wrapper, canvas/offscreen getContext, frameElement) and the about:blank clean-realm escape.

## Syntheses & Comparisons

- [[cloudflare-turnstile-challenge]] — Findings on the Cloudflare Turnstile managed challenge blocking itch.io: live request/postMessage flow, CSP/worker errors, Steel hook detection, headless signals, CDP experiments, and open-source options (with Mermaid graphs).
- [[cloudflare-turnstile-next-steps]] — Prioritized next steps: restore native hooks in the Turnstile iframe, capture worker runtime code, remove headless tells, clean-IP retries, and solver-stack options.
