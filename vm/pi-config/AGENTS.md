## git
the user manages all git repositories themselves. Never do commands like `git add` or try to push changes

## Web / HTTP requests
Use `bctl` for **all** HTTP/HTTPS requests and all web browsing, crawling, scraping, API calls, and asset
fetches. Do not use `curl`, `wget`, `httpie`, `python requests`, `node fetch`, or any other HTTP client
to fetch web content or build a crawler.

The browser session is already attached as `--session steel`. Typical workflow:

```bash
bctl --session steel open https://example.com   # navigate active tab
bctl --session steel snapshot                   # accessibility tree with e1/e2 refs
bctl --session steel text                        # visible text
bctl --session steel html                        # rendered DOM
bctl --session steel eval '<js>'                 # extract links/data from the live page
bctl --session steel network                     # inspect requests/responses
bctl --session steel cdp <Domain.method> '<json>' # arbitrary CDP call
```

For multi-step or repeated crawling, write a `bctl script FILE` workflow instead of shelling out to
another HTTP client. If a command fails with "daemon not reachable", run `bctl --session steel stop`
then `bctl --session steel attach --cdp 192.168.50.11:9223`; do not fall back to `curl`.

## Security testing
- **Mine client JS bundles first.** Before probing parameters manually, fetch the live page's JS
  bundles and grep them for endpoint paths, fetch/XHR calls, auth/CSRF headers, feature flags, and
  internal hosts. This builds the endpoint inventory fastest and surfaces hidden API routes.

## Wiki / documentation
`/home/ubuntu/docs` is a persistent host-shared directory (virtio-fs from `vm/pi/docs` on the host).
It is an LLM-maintained knowledge base following the LLM Wiki pattern. Before writing documentation
or working with sources there, read `/home/ubuntu/docs/AGENTS.md` and follow its schema:
`raw/` holds immutable sources, `wiki/` holds LLM-written pages, and `wiki/index.md` + `wiki/log.md`
must be kept up to date on every ingest, query, or lint pass.
