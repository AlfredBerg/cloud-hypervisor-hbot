---
name: information-disclosure
description: "Find and exploit information disclosure: robots/sitemaps, directory listings, comments, verbose errors/debug pages, backup files, source code/git history, TRACE/insecure config, and account data leaks. Use during recon and impact escalation."
---

# Information disclosure

Information disclosure (leakage) is sensitive data exposed to users: user data,
business data, technical details (versions, paths, source code, keys). It often
provides the missing piece for a higher-severity exploit.

Related skills: `path-traversal`, `authentication`, `access-control`,
`api-testing`, `web-llm-attacks`.

## 1. High-yield sources

- **`/robots.txt`, `/sitemap.xml`**: hidden/disallowed paths, admin panels,
  backups.
- **Directory listing**: requests to directories without index pages; may expose
  temp files, dumps, backups.
- **Developer comments**: HTML/JS comments, source maps, JS bundles, API
  responses.
- **Verbose error messages**: stack traces, DB/table/column names, template
  engine/framework versions, file paths, hostnames, credentials.
- **Debug pages/endpoints**: `/debug`, `/actuator`, `/server-status`, framework
  debug toolbars, `?debug=true`, profile endpoints; session variables, env vars,
  keys, paths.
- **User account pages / IDOR**: hidden fields, API keys, emails, other users'
  data via parameter tampering (cross-link `access-control`).
- **Backup files**: `index.php~`, `index.php.bak`, `.old`, `.orig`, `.save`,
  `.swp`, `.zip`, `.tar.gz`, `.sql`, `.git`, `.env`, config files.
- **Version control**: `/.git/` exposed; download repo/history, inspect diffs and
  hard-coded secrets. Also `.svn`, `.hg`.
- **Insecure configuration**: `TRACE` method echoing headers (internal auth
  headers); default pages; exposed actuators/admin consoles; directory indexes.
- **HTTP headers**: server/framework versions, `X-Powered-By`, `Via`, custom
  debug headers, CORS headers, CSP report endpoints.
- **Source maps**: `.js.map` files can reveal original source, endpoints, comments.
- **Third-party data**: public profiles, email/SMS content, social feeds, PDFs,
  image metadata (EXIF), logs, analytics endpoints.

## 2. Methodology

- Don't tunnel-vision on one vulnerability; note anything sensitive seen while
  testing other features.
- Fuzz parameters with unexpected types/values and compare status/length/timing/
  error text. Use Burp Intruder/Scanner, Param Miner/content discovery, and grep
  for keywords (`error`, `debug`, `SELECT`, `password`, `token`, `secret`,
  `api_key`, `internal`).
- Use Burp engagement tools: Search (regex/negative), Find comments, Discover
  content.
- Check response headers and source maps for every JS/CSS asset.
- Test HTTP methods (`OPTIONS`, `TRACE`) and content types; request backup
  extensions around discovered files.
- Try/compare error responses to "engineer" useful errors (e.g. invalid IDs,
  wrong types, overflow) and extract data from messages.
- Check whether data is public-only or crosses users/roles; test with two
  accounts.
- Assess impact: does the leak enable account takeover, auth bypass, internal
  access, or chained exploits?

## 3. Verification

Document exact URL/request/response, the sensitive data, and how it can be used
(e.g. leaked internal header enables auth bypass, leaked `.git` credentials,
leaked reset token). Avoid dumping unrelated personal data beyond proof.

## 4. Prevention

- Remove developer comments, debug endpoints, sample/test data, backups, and
  VCS directories from production deployments.
- Use generic error messages and disable debug mode/stack traces for users.
- Configure directory listings off; block access to `.git`, `.env`, backup
  patterns, source maps (or serve them only where intended).
- Disable unnecessary HTTP methods (TRACE) and default admin consoles; patch
  frameworks/third-party components.
- Review API responses for excessive data/private fields; enforce field-level
  authorization.
- Treat sensitive data consistently across logs, errors, URLs, referrers, and
  third-party analytics.
