---
name: sensitive-data-recon
description: Quickly capture a page's HTML, JS/CSS/JSON assets, inline config, and observed API/network responses with bctl, then flag potential exposed secrets, internal config, keys/tokens, and debug artifacts for deeper agent investigation.
---

# Sensitive data recon (fast triage)

Use `scripts/scan_sensitive.py` from a target work directory so `.bctl/` and
output stay out of the reusable tool.

Goal: produce a small, deduplicated shortlist of **potential** sensitive areas
(secrets, internal config, API response data, source maps, env references) that
an agent can inspect more closely. It is heuristic triage, not proof that a
value is a live secret. See `ARCHITECTURE.md` for Mermaid diagrams of the
capture, rule, and output flow.

## Run

Capture a live page and its observed responses/assets:

```bash
mkdir -p /path/to/target-workdir && cd /path/to/target-workdir
python3 /path/to/web-hbot/.agents/skills/sensitive-data-recon/scripts/scan_sensitive.py \
  --session recon --start --url https://target.example/ --wait-ms 5000 \
  --out sensitive-scan
```

Or scan existing files/artifacts (for example a previous `url-extraction`
output) without a browser:

```bash
python3 .../scan_sensitive.py --scan-dir url-extraction --out sensitive-scan
```

Flags:
- `--include-cross-origin` — also capture/scan cross-origin text responses/assets
  (default same-origin only).
- `--include-locales` — also fetch referenced translation/locale bundles
  (default: still scanned if present in `--scan-dir`, but skipped when fetching
  discovered assets and for broad heuristic rules).
- `--max-assets N` (default 80), `--max-response-mb N` (default 25).
- Start with `--start` (isolated headless session) if no bctl session is running;
  stop it with `bctl --session recon stop` when finished.

## What it captures

- Page DOM/HTML, console, network metadata (`raw/`).
- Observed network response bodies via CDP `Network.getResponseBody` into
  `responses/` — includes `fetch`/XHR/API JSON, error bodies (401/403), document
  HTML, scripts, and stylesheets that were actually requested during load.
- Statically referenced same-origin JS/CSS/JSON/wasm/source-map assets discovered
  in HTML/JS/CSS/config into `assets/`, including bundles not loaded on the page.
- Text response bodies only; binary/font/image responses are skipped.

## What it flags

- **High:** known secret formats (private keys, cloud/provider keys, GitHub/Slack/
  npm tokens, Stripe live secrets, credential-bearing URLs/connection strings).
- **Medium:** literal values for secret-like config fields (`apiKey`, `secret`,
  `password`, tokens, etc.), ALL_CAPS env-style assignments, strong internal/
  private hosts.
- **Low / leads:** public client identifiers (analytics IDs, Sentry DSNs,
  publishable keys), CSRF tokens, config endpoint/base URLs, staging/dev-looking
  hosts, source map refs, high-entropy values next to key-like names.
- **Areas to dig deeper:** inline JSON/config script blobs, captured API/
  response files, environment variable references, source maps, config URLs,
  and observed endpoint paths.

## Output

Start with `report.md`; use `findings.json` for full values/occurrences.

- `report.md` — grouped findings, occurrences with file:line and snippets, and
  follow-up areas.
- `findings.json` — structured findings, inline config details, env refs,
  source maps, hosts, and summary counts.
- `raw/` — `page.html`, `network.json`, `console.txt`, `page-meta.json`.
- `responses/` — captured network/API response bodies + `_fetch-log.json`.
- `assets/` — additionally fetched referenced assets.

## Agent workflow

1. Read `summary` / `report.md`; start with high/medium findings and inline
   config blobs.
2. Open each candidate in its source file and decide whether it is a privileged
   credential, a client-public identifier, or merely internal intel.
3. Inspect captured API responses (`responses/`), inline config, source map refs,
   and env references for deeper leads (internal hosts, feature flags, IDs,
   permission data, endpoints).
4. Only then dig further (e.g. inspect usage in bundles, check whether endpoints
   enforce auth) within authorized scope. Never test live credentials or
   mutate/guess against production systems.
5. Keep target-specific wrappers/findings in the target folder, never in this
   skill.

## Limits

- Heuristic patterns produce false positives/negatives; minified or runtime-built
  values may only appear as fragments.
- Captures responses observed during page load (bounded by bctl's event buffer);
  it does not crawl or brute-force APIs, and only re-fetches discovered assets.
- Public keys (analytics, Sentry DSN, publishable keys) are often intended to be
  client-visible — record them as inventory/leads unless they grant broader access.
