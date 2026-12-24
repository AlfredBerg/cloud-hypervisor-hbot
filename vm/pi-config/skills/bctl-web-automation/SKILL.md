---
name: bctl-web-automation
description: Recipes beyond basic bctl use for live web apps — same-origin API calls from page context, browser-driven BFS crawling, targeted JS-bundle logic inspection, and iterative rule-based form play. Use when static page reading or asset URL extraction is not enough.
---

# bctl web automation recipes

These build on the base `bctl` skill; use that skill for CLI basics, session
setup, snapshots, clicking/filling, network inspection, and screenshots.

## Call site APIs from same-origin page context

`bctl eval` can run `fetch()` relative to the active tab's origin, avoiding
any external HTTP client. Navigate to the site first so relative URLs resolve.

```bash
bctl --session steel open https://neal.fun/password-game/
bctl --session steel eval \
  'fetch("/api/password-game/wordle?date=2026-12-24").then(r=>r.text())'
```

- `bctl eval` awaits the promise; return `.then(r=>r.text())` or
  `.then(r=>r.json())` and parse as needed.
- In a Python/shell driver, JSON-decode the bctl stdout; if the result is still
  a string, decode twice.
- Find author-provided endpoints from filtered network output instead of
  guessing paths.

## Browser-driven BFS crawler

For API-backed sites, fetch one page record + links per `bctl eval` call and
drive the BFS from a local script. This keeps all HTTP inside the browser
session and avoids html scraping.

See `/home/ubuntu/crawl_via_bctl.py` for a working Wikipedia example:
- `open` the wiki main page once to set the fetch origin;
- query the MediaWiki API with `prop=extracts|links|info`;
- write one JSONL record per page with depth and link count.

## Targeted JS-bundle logic inspection

To understand dynamic rules/validation without pulling a bundle into context,
fetch it in-page and return only a substring window around a keyword:

```bash
bctl --session steel eval \
  "fetch('/_nuxt/CHUNK.js').then(r=>r.text()).then(t=>{let i=t.indexOf('moon');return i<0?'no':t.slice(i-400,i+600)})"
```

- Get chunk names from `[...document.scripts].map(s=>s.src)`.
- Probe a bundle cheaply with `.then(t=>t.length)` first.
- A rule function's branch structure (e.g. accepted emoji arrays, date logic)
  is often directly readable in the window.

## Iterative rule-based form play

When a page reveals new constraints after each valid input:
1. Set a candidate with `fill`.
2. Re-read `text` after a short wait; do not assume earlier constraints stay
   valid when adding characters for later ones.
3. When a rule references external changing data (daily answer, moon phase),
   query the page's own API or inspect its rule logic rather than guessing.
4. Rebalance overlapping constraints deliberately (e.g. required substring
   digits also count toward a digit-sum rule).
