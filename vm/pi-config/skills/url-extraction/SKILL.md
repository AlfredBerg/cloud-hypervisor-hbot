---
name: url-extraction
description: Visit a site with bctl and statically extract URL-like references from the live page and its JS/CSS/JSON bundles, including unloaded lazy bundles. Use for route/endpoint/embedded-origin/asset recon.
---

# URL extraction

Use `scripts/extract_urls.py` from a target work directory (so `.bctl/` and
output stay out of the reusable tool).

## Run

```bash
mkdir -p /path/to/target-workdir && cd /path/to/target-workdir
python3 /path/to/web-hbot/.agents/skills/url-extraction/scripts/extract_urls.py \
  --session recon --out url-extraction --start \
  --open https://target.example/ --wait-ms 5000 --max-assets 200
```

Or attach to an already-open bctl session:
```bash
python3 .../extract_urls.py --session recon --out url-extraction --wait-ms 0
bctl --session recon stop
```

Flags: `--include-cross-origin` fetches cross-origin JS/CSS/JSON too;
`--no-fetch` skips asset downloads; `--max-assets N` caps downloads.

## What it extracts

- Absolute URLs for any RFC scheme (`http(s)`, `ws(s)`, `ftp`, `file`, custom
  `foo://...`, etc.), protocol-relative URLs, opaque schemes (`mailto:`, `tel:`...)
- Root-relative paths, relative paths, query/fragment routes, and JS template
  URLs with nested `${...}` placeholders
- Bare hostnames/IPs/host:port, validated against the full bundled IANA TLD
  list (`scripts/tlds-alpha-by-domain.txt`), not a small TLD regex
- HTML attributes, CSS `url()`/`@import`, observed network/DOM/performance URLs
- Follows asset references recursively to fetch same-origin JS/CSS/JSON/source
  maps, including bundles only named in config/manifest data

## Output

`--out DIR`:
- `raw/` — `page.html`, `network.json`, `console.txt`, `page-meta.json`
- `assets/` — downloaded assets + `_fetch-log.json`
- `urls/` — `urls.json` (`url`, `kinds`, `sources` provenance) and sorted lists:
  `all-urls.txt`, `absolute-urls.txt`, `resolved-urls.txt`,
  `same-origin-urls.txt`, `external-urls.txt`, `paths.txt`, `domains.txt`,
  `assets.txt`
- `summary.json` — counts

Start with `summary.json`, then `urls/same-origin-urls.txt` and
`urls/paths.txt` for endpoints/routes; use `urls.json` sources to see which
bundle mentioned a URL.

## Limits

Static string/template extraction only: runtime-concatenated or obfuscated URLs
may appear only as fragments. Only same-origin assets are fetched by default.
Relative-path/JS-noise false positives are possible; focus on URL/route shapes
and provenance. Keep target-specific wrappers/artifacts in the target folder,
never in this skill.
