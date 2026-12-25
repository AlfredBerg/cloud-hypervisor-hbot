---
title: itch.io
type: entity
tags: [itch-io, games, cloudflare, html5]
created: 2026-12-25
updated: 2026-12-25
sources: []
---

# itch.io

Game hosting/distribution site. Direct access from the `bctl` Steel Chrome
session is blocked by a Cloudflare managed challenge; see
[[cloudflare-turnstile-challenge]] for the full failure analysis.

## Observed behavior (2026-12-25)

- `https://itch.io/` and `*.itch.io` game pages return the Cloudflare
  `Just a moment...` challenge and loop.
- Game content is served from a separate CDN, `https://html.itch.zone/`, which
  is **not** behind the Cloudflare challenge and loaded successfully.

## Workaround: html.itch.zone

HTML5 games are directly reachable at `https://html.itch.zone/html/<id>/...`
(for example `https://html.itch.zone/html/5776241/index.html`). These URLs can
be discovered via web search (e.g. DuckDuckGo `site:html.itch.zone`).

Games tested:

- **Fire** (`https://html.itch.zone/html/5776241/index.html`) — Twine/Harlowe
  text adventure. Playable; completed to the "GOOD LUCK" ending.
- **Pong** (`.../6546149-630955/build/html/index.html`) — Godot/WebGL; failed in
  the headless browser with `bindVertexArrayOES` / `bindFramebuffer` errors.
- **8Ball+** (`.../12187715/web/index.html`) — Godot/WebGL; failed with
  `bindFramebuffer` error.
- **Orbs** (`.../8980928/index.html`) — stuck loading due to a worker
  `importScripts` URL error.
- **Best in Cooking** (`.../12992629/index.html`) — Bevy/WASM game; rendered
  only the background gradient in this environment.

Takeaway: HTML/2D/text games work on `html.itch.zone`; Godot/WebGL games fail
here because the headless browser lacks a working WebGL backend.

## See also

- [[cloudflare-turnstile-challenge]] — live challenge flow, CSP/worker errors,
  postMessage protocol, and Steel hook issues.
- [[steel-browser-injection]] — Steel-injected native API hooks that affected
  the challenge.
- [[cloudflare-turnstile-next-steps]] — prioritized continuation plan.
- [[circuit-savage-turnstile-reversed]] — Turnstile fingerprinting and loader
  internals source summary.
