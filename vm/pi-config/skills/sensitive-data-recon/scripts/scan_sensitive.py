#!/usr/bin/env python3
"""Capture a page's assets/API responses and flag potential sensitive data.

Target-agnostic triage helper. It is deliberately heuristic: the goal is a
fast, deduplicated shortlist of areas worth deeper agent inspection, not proof
that a value is a live secret.

Modes:
  --url URL       Drive a bctl Chrome session, capture the page HTML, observed
                  network response bodies (including API/XHR responses), and
                  statically referenced same-origin JS/CSS/JSON/map assets.
  --scan-dir DIR  Scan an existing directory of files (for example a previous
                  url-extraction output) without using a browser.
"""

import argparse
import base64
import hashlib
import json
import math
import os
import re
import subprocess
import time
import urllib.parse
from collections import Counter, defaultdict

# ---------------------------------------------------------------------------
# bctl helpers
# ---------------------------------------------------------------------------


def bctl(session, *args, check=True, timeout=180):
    cmd = ["bctl", "--session", session, *args]
    p = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed: {p.stderr or p.stdout}")
    return p.stdout


def bctl_eval(session, js, timeout=180):
    out = bctl(session, "eval", js, timeout=timeout)
    return out[:-1] if out.endswith("\n") else out


def bctl_eval_json(session, js, timeout=180):
    return json.loads(bctl_eval(session, js, timeout=timeout))


def bctl_cdp_json(session, method, params=None):
    raw = bctl(session, "cdp", method, json.dumps(params or {}), check=False)
    try:
        return json.loads(raw)
    except Exception:
        return None


def session_running(session):
    p = subprocess.run(["bctl", "--session", session, "status"],
                       text=True, capture_output=True)
    try:
        return p.returncode == 0 and bool(json.loads(p.stdout).get("running"))
    except Exception:
        return False


def fetch_in_page(session, url):
    js = """(async () => {
      try {
        const r = await fetch(%s, {credentials: 'include'});
        return {ok: r.ok, status: r.status, contentType:
          r.headers.get('content-type') || '', text: await r.text()};
      } catch (e) {
        return {ok: false, status: 0, contentType: '', text: '', error: String(e)};
      }
    })()""" % json.dumps(url)
    return bctl_eval_json(session, js)


# ---------------------------------------------------------------------------
# Capture helpers
# ---------------------------------------------------------------------------

ASSET_EXT_RE = re.compile(
    r"(?i)\.(?:m?js|cjs|css|json|map|wasm|xml|ya?ml|txt)(?:[?#]|$)")
LOCALE_ASSET_RE = re.compile(
    r"(?i)(?:^|[/_.-])(?:translations?|locales?|i18n|l10n)(?:[/_.-]|$)")
TEXT_MIME_RE = re.compile(
    r"(?i)^(?:text/|application/(?:json|javascript|xml|x-www-form-urlencoded|"
    r"graphql|x-yaml|yaml)|application/[\w.+-]+\+json)")
TEXT_EXTS = {
    ".html", ".htm", ".js", ".mjs", ".cjs", ".css", ".json", ".map",
    ".xml", ".txt", ".yaml", ".yml", ".env", ".svg", ".graphql", ".gql",
}


def clean_url(u):
    u = u.strip()
    while u and u[-1] in ".,;\"'`)]}":
        u = u[:-1]
    return u


def dest_for(root, url, suffix=""):
    p = urllib.parse.urlsplit(url)
    path = re.sub(r"[^A-Za-z0-9._/@=-]", "_", p.path.lstrip("/") or "index")
    if p.query:
        path += "__q_" + re.sub(r"[^A-Za-z0-9._=-]", "_", p.query)[:100]
    if suffix:
        path += suffix
    host = re.sub(r"[^A-Za-z0-9.-]", "_", p.netloc)
    return os.path.join(root, host, path)


def is_asset_url(u):
    try:
        p = urllib.parse.urlsplit(u)
    except Exception:
        return False
    if p.scheme not in ("http", "https"):
        return False
    if "${" in u or "{" in u:
        return False
    return bool(ASSET_EXT_RE.search(p.path))


def looks_locale_asset(url):
    p = urllib.parse.urlsplit(url)
    return bool(LOCALE_ASSET_RE.search(p.path))


def extract_asset_refs(text, base_url, base_host, include_cross_origin=False):
    """Find quoted asset-like URLs/paths in HTML/JS/CSS/JSON text."""
    found = set()
    patterns = [
        r"""(?i)["'`]([^"'`\s<>]{1,500}?\.(?:m?js|cjs|css|json|map|wasm|xml|ya?ml)(?:[?#][^"'`\s<>]*)?)["'`]""",
        r"""(?i)\b(?:src|href)\s*=\s*["']([^"']+?\.(?:m?js|cjs|css|json|map|wasm)(?:[?#][^"']*)?)["']""",
        r"""(?i)sourceMappingURL\s*=\s*([^\s"'`*<>]+)""",
    ]
    for pat in patterns:
        for m in re.finditer(pat, text):
            c = clean_url(m.group(1))
            if not c or c.startswith(("data:", "blob:", "javascript:", "mailto:", "tel:")):
                continue
            if "${" in c or "{" in c:
                continue
            try:
                u = urllib.parse.urldefrag(urllib.parse.urljoin(base_url, c))[0]
                p = urllib.parse.urlsplit(u)
            except Exception:
                continue
            if p.scheme not in ("http", "https"):
                continue
            if not include_cross_origin and p.netloc.lower() != base_host:
                continue
            if is_asset_url(u):
                found.add(u)
    return found


def capture_network_responses(session, out_dir, base_url, include_cross_origin,
                              max_response_mb, log):
    """Read response bodies of captured Network.responseReceived events."""
    base_host = urllib.parse.urlsplit(base_url).netloc.lower()
    events_raw = bctl(session, "events", "--domain", "Network", "--limit", "500",
                      check=False)
    try:
        events = json.loads(events_raw)
    except Exception:
        events = []

    requests = {}
    responses = []
    for ev in events:
        if not isinstance(ev, dict):
            continue
        method = ev.get("method")
        params = ev.get("params") or {}
        if method == "Network.requestWillBeSent":
            req = params.get("request") or {}
            requests[params.get("requestId")] = {
                "url": req.get("url"),
                "method": req.get("method", "GET"),
                "type": params.get("type", ""),
            }
        elif method == "Network.responseReceived":
            resp = params.get("response") or {}
            requests.setdefault(params.get("requestId"), {})
            responses.append((params.get("requestId"), params, resp))

    responses_dir = os.path.join(out_dir, "responses")
    os.makedirs(responses_dir, exist_ok=True)
    captured = {}
    seen_get = set()
    limit_bytes = max_response_mb * 1024 * 1024 if max_response_mb > 0 else 0

    for req_id, params, resp in responses:
        url = resp.get("url") or ""
        if not url or url.startswith(("data:", "blob:")):
            continue
        try:
            p = urllib.parse.urlsplit(url)
        except Exception:
            continue
        if p.scheme not in ("http", "https"):
            continue
        if not include_cross_origin and p.netloc.lower() != base_host:
            continue
        mime = (resp.get("mimeType") or "").lower()
        rtype = (params.get("type") or "").lower()
        textual = (TEXT_MIME_RE.search(mime) or rtype in
                   ("document", "script", "stylesheet", "xhr", "fetch"))
        if not textual:
            continue
        req = requests.get(req_id) or {}
        method = (req.get("method") or "GET").upper()
        if method == "GET":
            if url in seen_get:
                continue
            seen_get.add(url)
        suffix = "" if method == "GET" else "__" + method
        body = bctl_cdp_json(session, "Network.getResponseBody",
                             {"requestId": req_id})
        item = {
            "url": url, "method": method, "status": resp.get("status"),
            "contentType": resp.get("mimeType") or "",
            "type": params.get("type", ""),
            "bytes": 0, "ok": False, "error": None,
        }
        if not body or body.get("error"):
            item["error"] = (body or {}).get("error", "no response body")
            log.append(item)
            continue
        text = body.get("body")
        if body.get("base64Encoded") and isinstance(text, str):
            try:
                raw = base64.b64decode(text)
                if b"\x00" in raw[:4096]:
                    item["error"] = "binary response skipped"
                    log.append(item)
                    continue
                text = raw.decode("utf-8", errors="replace")
            except Exception as e:
                item["error"] = f"decode failed: {e}"
                log.append(item)
                continue
        if not isinstance(text, str):
            item["error"] = "non-text response"
            log.append(item)
            continue
        if limit_bytes and len(text.encode("utf-8", errors="replace")) > limit_bytes:
            item["error"] = f"skipped > {max_response_mb}MB"
            log.append(item)
            continue
        if "\x00" in text[:4096]:
            item["error"] = "binary content skipped"
            log.append(item)
            continue
        dest = dest_for(responses_dir, url, suffix)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
        item.update({
            "ok": True, "bytes": len(text.encode("utf-8", errors="replace")),
            "file": os.path.relpath(dest, out_dir),
            "sha256": hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest(),
        })
        captured[url] = dest
        log.append(item)
    return captured


def capture_page(session, out_dir, url, wait_ms, include_cross_origin,
                 max_assets, max_response_mb, include_locales):
    raw_dir = os.path.join(out_dir, "raw")
    assets_dir = os.path.join(out_dir, "assets")
    responses_dir = os.path.join(out_dir, "responses")
    for d in (raw_dir, assets_dir, responses_dir):
        os.makedirs(d, exist_ok=True)

    bctl(session, "open", url)
    if wait_ms > 0:
        time.sleep(wait_ms / 1000.0)

    page_html = bctl_eval(session, "document.documentElement.outerHTML")
    with open(os.path.join(raw_dir, "page.html"), "w", encoding="utf-8") as f:
        f.write(page_html)
    net_raw = bctl(session, "network", "--limit", "500")
    with open(os.path.join(raw_dir, "network.json"), "w", encoding="utf-8") as f:
        f.write(net_raw)
    try:
        network = json.loads(net_raw)
    except Exception:
        network = []
    with open(os.path.join(raw_dir, "console.txt"), "w", encoding="utf-8") as f:
        f.write(bctl(session, "console", "--limit", "200", check=False))
    meta = bctl_eval_json(session, """JSON.stringify({
      url: location.href, title: document.title,
      scripts: [...document.scripts].map(s => s.src || null).filter(Boolean),
      links: [...document.querySelectorAll('link')].map(l => l.href),
      iframes: [...document.querySelectorAll('iframe')].map(f => f.src),
      resources: performance.getEntriesByType('resource').map(r => r.name)
    })""")
    with open(os.path.join(raw_dir, "page-meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    base_url = meta.get("url") or url
    base_host = urllib.parse.urlsplit(base_url).netloc.lower()

    fetch_log = []
    captured = capture_network_responses(
        session, out_dir, base_url, include_cross_origin,
        max_response_mb, fetch_log)

    observed = set()
    for n in network:
        if n.get("url"):
            observed.add(n["url"])
    for r in meta.get("resources", []) or []:
        observed.add(r)
    for key in ("scripts", "links", "iframes"):
        observed.update(u for u in (meta.get(key) or []) if u)

    queue = {}

    def enqueue(u):
        if not u or "${" in u or "{" in u:
            return
        try:
            u = urllib.parse.urldefrag(urllib.parse.urljoin(base_url, u))[0]
            p = urllib.parse.urlsplit(u)
        except Exception:
            return
        if p.scheme not in ("http", "https"):
            return
        if not include_cross_origin and p.netloc.lower() != base_host:
            return
        if not is_asset_url(u):
            return
        if u in captured:
            return
        if not include_locales and looks_locale_asset(u):
            return
        queue.setdefault(u, None)

    for u in observed:
        enqueue(u)
    texts_for_refs = [page_html]
    for path in captured.values():
        try:
            if os.path.getsize(path) <= 20 * 1024 * 1024:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    texts_for_refs.append(f.read())
        except OSError:
            pass
    for text in texts_for_refs:
        for u in extract_asset_refs(text, base_url, base_host,
                                    include_cross_origin):
            enqueue(u)

    seen = set()
    while queue and len(seen) < max_assets:
        # Prefer main bundles/json over locale-like bundles.
        candidates = sorted(queue.keys(),
                            key=lambda u: (looks_locale_asset(u), u))
        asset_url = candidates[0]
        queue.pop(asset_url, None)
        if asset_url in seen:
            continue
        seen.add(asset_url)
        res = fetch_in_page(session, asset_url)
        text = res.get("text") or ""
        ct = res.get("contentType", "")
        item = {
            "url": asset_url, "method": "GET", "status": res.get("status"),
            "contentType": ct, "type": "asset", "bytes": len(text),
            "ok": bool(res.get("ok")), "error": res.get("error"),
        }
        fetch_log.append(item)
        if not res.get("ok") or not text:
            continue
        if "\x00" in text[:4096]:
            item["ok"] = False
            item["error"] = "binary content skipped"
            continue
        if not (TEXT_MIME_RE.search(ct) or is_asset_url(asset_url) or
                asset_url.split("?")[0].endswith(".map")):
            continue
        dest = dest_for(assets_dir, asset_url)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
        item["file"] = os.path.relpath(dest, out_dir)
        item["sha256"] = hashlib.sha256(
            text.encode("utf-8", errors="replace")).hexdigest()
        for u in extract_asset_refs(text, asset_url, base_host,
                                    include_cross_origin):
            if u not in captured and u not in seen:
                enqueue(u)

    with open(os.path.join(out_dir, "responses", "_fetch-log.json"), "w",
              encoding="utf-8") as f:
        json.dump(fetch_log, f, indent=2)
    return base_url, meta, network


# ---------------------------------------------------------------------------
# Detection rules
# ---------------------------------------------------------------------------

KNOWN_PATTERNS = [
    ("private_key_block", "high", "credentials",
     r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
     "PEM private key block"),
    ("aws_access_key_id", "high", "credentials",
     r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b",
     "AWS access key ID"),
    ("google_api_key", "high", "credentials",
     r"\bAIza[0-9A-Za-z_\-]{35}\b",
     "Google API key"),
    ("github_token", "high", "credentials",
     r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|github_pat_[A-Za-z0-9_]{20,}",
     "GitHub token"),
    ("npm_token", "high", "credentials",
     r"\bnpm_[A-Za-z0-9]{36}\b", "npm token"),
    ("slack_token", "high", "credentials",
     r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b", "Slack token"),
    ("slack_webhook", "high", "credentials",
     r"https://hooks\.slack\.com/services/[A-Za-z0-9/_-]{20,}",
     "Slack webhook URL"),
    ("stripe_live_secret", "high", "credentials",
     r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}\b", "Stripe live secret key"),
    ("stripe_publishable", "low", "public-client-key",
     r"\bpk_live_[0-9A-Za-z]{16,}\b",
     "Stripe publishable key (client-side by design; note for inventory)"),
    ("openai_anthropic_key", "high", "credentials",
     r"\bsk-(?:ant-|proj-)[A-Za-z0-9_-]{20,}\b",
     "Provider API key"),
    ("jwt_token", "medium", "credentials",
     r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b",
     "JWT-like token"),
    ("database_connection_string", "high", "credentials",
     r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|amqp|amqps|mssql|sqlserver)://[^/\s\"'`<>:@]+:[^/\s\"'`<>@]+@[^\s\"'`<>]+",
     "Connection string with embedded credentials"),
    ("basic_auth_url", "high", "credentials",
     r"https?://[^/\s\"'`<>:@]+:[^/\s\"'`<>@]+@[A-Za-z0-9.-]+",
     "URL with embedded credentials"),
    ("sentry_dsn", "low", "public-client-key",
     r"https://[0-9a-f]{32}@[A-Za-z0-9.-]+/[0-9]+",
     "Sentry DSN (public client key; reveals project/org identifiers)"),
    ("analytics_measurement_id", "low", "public-client-key",
     r"\bG-[A-Z0-9]{8,12}\b", "Google Analytics measurement ID"),
]

# Keyword-first assignment scanning avoids nested-quantifier regex backtracking
# on multi-megabyte minified bundles: find a key-ish keyword, then expand to
# the enclosing identifier and parse a nearby quoted value.
KEYWORD_RE = re.compile(
    r"(?i)(?:api[_-]?key|apikey|client[_-]?secret|private[_-]?key|"
    r"access[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|"
    r"session[_-]?token|bearer[_-]?token|id[_-]?token|sdk[_-]?key|"
    r"consumer[_-]?key|app[_-]?key|client[_-]?id|tenant[_-]?id|"
    r"app[_-]?id|webhook|password|passwd|pwd|credential|authorization|"
    r"csrf[_-]?token|xsrf[_-]?token|dsn|secret|token|"
    r"base_?url|baseurl|api_?url|server_?url|endpoint|host(?:name)?|"
    r"displayurl[a-z0-9_-]*|origin|domain)"
)
SECRET_KEY_RE = re.compile(
    r"(?i)(?:api[_-]?key|apikey|secret|private[_-]?key|access[_-]?key|"
    r"access[_-]?token|auth[_-]?token|refresh[_-]?token|session[_-]?token|"
    r"bearer[_-]?token|id[_-]?token|sdk[_-]?key|consumer[_-]?key|"
    r"app[_-]?key|client[_-]?id|tenant[_-]?id|app[_-]?id|webhook|"
    r"password|passwd|pwd|credential|authorization|dsn|"
    r"csrf[_-]?token|xsrf[_-]?token|token)"
)
CONFIG_KEY_RE = re.compile(
    r"(?i)(?:base_?url|baseurl|api_?url|server_?url|endpoint|host(?:name)?|"
    r"displayurl[a-z0-9_-]*|origin|domain)"
)
ENV_ASSIGN_RE = re.compile(
    r"""\b(?P<key>[A-Z][A-Z0-9_]{3,80})\s*[:=]\s*(?:"(?P<v1>[^"\n]{6,300})"|'(?P<v2>[^'\n]{6,300})'|`(?P<v3>[^`\n$]{6,300})`)"""
)
ENV_KEY_RE = re.compile(
    r"(?i)(?:API_?KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|DSN|AUTH|"
    r"PRIVATE_?KEY|ACCESS_?KEY|CLIENT_?KEY|SDK_?KEY|WEBHOOK)")
KEY_NAME_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:-$")
ENV_REF_RE = re.compile(
    r"""(?i)(?:process\.env|import\.meta\.env|Deno\.env\.get\(\s*["']|Bun\.env)\.?([A-Z][A-Z0-9_]{2,60})"""
)
INLINE_CONFIG_RE = re.compile(
    r"""(?is)<script\b([^>]*)>(.*?)</script>"""
)
SOURCE_MAP_RE = re.compile(
    r"""(?i)(?://[#@]\s*sourceMappingURL=|/\*[#@]\s*sourceMappingURL=)\s*([^\s*"'`<>]+)"""
)
URL_RE = re.compile(r"""(?i)https?://[^\s"'`<>\\]+""")
ENTROPY_STR_RE = re.compile(r"""["'`]([A-Za-z0-9+/=_-]{24,128})["'`]""")

PLACEHOLDER_WORDS = {
    "undefined", "null", "true", "false", "none", "nan", "infinity",
    "password", "passwd", "secret", "token", "apikey", "api_key",
    "api-key", "required", "optional", "hidden", "string", "number",
    "boolean", "object", "array", "function", "text/plain", "text/html",
    "application/json", "application/javascript", "application/xml",
    "x-www-form-urlencoded", "multipart/form-data", "bearer", "basic",
    "authorization", "content-type", "accept", "get", "post", "put",
    "delete", "patch", "email", "username", "login", "logout",
    "current-password", "new-password", "off", "on", "inherit", "initial",
    "unset", "auto", "none", "public", "private", "default", "example",
    "changeme", "placeholder", "your-api-key", "your_api_key", "todo",
    "no-check", "opt-in", "no-cache", "same-origin", "no-referrer",
    "cors", "include", "omit", "strict-origin-when-cross-origin",
}
MIME_VALUE_RE = re.compile(r"(?i)^(?:text|application|image|font|audio|video)/[\w.+-]+$")
ASSET_VALUE_RE = re.compile(
    r"(?i)^(?:https?://\S+)?[\w./~@%+-]+\.(?:m?js|cjs|css|map|png|jpe?g|gif|svg|webp|ico|woff2?|ttf|eot|wasm)(?:[?#]\S*)?$")
HOSTISH_RE = re.compile(r"(?i)^[a-z0-9.-]+\.[a-z]{2,}(?::\d+)?$")
INTERNAL_HOST_LABEL_RE = re.compile(
    r"(?i)^(?:internal|intranet|corp|staging|stg|preprod|uat|dev|test|qa|sandbox|lan)(?:[-0-9]|$)")
STRONG_INTERNAL_HOST_RE = re.compile(
    r"(?i)(?:^|[.-])(?:internal|intranet|corp|lan)(?:[.-]|$)")
PRIVATE_IP_RE = re.compile(
    r"^(?:10\.|127\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|169\.254\.)")


def unescape_value(s):
    return (s.replace('\\"', '"').replace("\\'", "'").replace("\\/", "/")
            .replace("\\n", "\n").replace("\\t", "\t"))


def meaningful_value(v, key=""):
    v = unescape_value(v).strip()
    if not v or len(v) < 4 or len(v) > 300:
        return False
    low = v.lower()
    if low in PLACEHOLDER_WORDS:
        return False
    if " " in v:
        # Natural-language labels/descriptions in UI bundles are not literal
        # credential values; high-signal known patterns still catch real keys.
        return False
    if any(x in v for x in ("${", "{{", "}}", "=>", "function(", "undefined")):
        return False
    if re.fullmatch(r"(?i)(?:true|false|null|undefined|none|nan|infinity|-?\d+(?:\.\d+)?)", v):
        return False
    if MIME_VALUE_RE.match(v) or ASSET_VALUE_RE.match(v):
        return False
    if re.fullmatch(r"(?:[A-Za-z_][A-Za-z0-9_]*\.){2,}[A-Za-z_][A-Za-z0-9_]*", v):
        return False  # dotted identifier/namespace, e.g. UI template name
    if low.startswith(("http://", "https://")):
        return False
    if re.search(r"(?i)csrf|xsrf", key):
        # Expected in many apps; still note if it looks like a long token.
        return len(v) >= 20
    # Filter short lowercase labels/identifiers used in UI code.
    classes = 0
    if re.search(r"[a-z]", v) and re.search(r"[A-Z]", v):
        classes += 1
    if re.search(r"\d", v):
        classes += 1
    if re.search(r"[^A-Za-z0-9]", v):
        classes += 1
    if len(v) >= 16:
        classes += 1
    if classes == 0:
        return False
    if len(v) < 8 and classes < 2:
        return False
    # Single lowercase/identifier-like word under a noisy key (e.g. tokenType).
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", v) and len(v) < 12 and not re.search(r"\d", v):
        return False
    return True


def shannon_entropy(s):
    if not s:
        return 0.0
    counts = Counter(s)
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def line_col(text, pos):
    line = text.count("\n", 0, pos) + 1
    last = text.rfind("\n", 0, pos)
    col = pos - last if last != -1 else pos + 1
    return line, col


def snippet(text, start, end, pad=70):
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    return re.sub(r"\s+", " ", text[a:b]).strip()[:320]


class Findings:
    def __init__(self):
        self.items = {}
        self.values = set()
        self.env_refs = defaultdict(lambda: {"count": 0, "examples": []})
        self.inline_configs = []
        self.source_maps = set()
        self.config_urls = set()
        self.internal_hosts = set()
        self.files_scanned = []
        self.bytes_scanned = 0

    def add(self, rule, confidence, category, value, reason, file_rel,
            text, pos, end_pos, key=None):
        value = value.strip()
        if not value:
            return
        display_value = value if len(value) <= 300 else value[:297] + "..."
        k = (rule, display_value)
        self.values.add(value)
        item = self.items.get(k)
        if item is None:
            item = {
                "rule": rule, "confidence": confidence, "category": category,
                "value": display_value, "reason": reason,
                "key": key, "occurrences": [], "count": 0,
                "files": set(),
            }
            self.items[k] = item
        item["count"] += 1
        item["files"].add(file_rel)
        if len(item["occurrences"]) < 12:
            ln, col = line_col(text, pos)
            occ = {
                "file": file_rel, "line": ln, "col": col,
                "snippet": snippet(text, pos, end_pos),
            }
            if occ not in item["occurrences"]:
                item["occurrences"].append(occ)

    def add_env_ref(self, var, file_rel, text, pos):
        entry = self.env_refs[var]
        entry["count"] += 1
        if len(entry["examples"]) < 3:
            ln, col = line_col(text, pos)
            ex = {"file": file_rel, "line": ln, "col": col}
            if ex not in entry["examples"]:
                entry["examples"].append(ex)


def scan_text_file(path, file_rel, findings, base_host):
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    if size > 60 * 1024 * 1024:
        return
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except OSError:
        return
    if "\x00" in text[:4096]:
        return
    if not text:
        return
    findings.files_scanned.append(file_rel)
    findings.bytes_scanned += len(text.encode("utf-8", errors="replace"))
    is_locale = bool(LOCALE_ASSET_RE.search(file_rel))
    found_values = set()

    def record(rule, conf, cat, value, reason, pos, end_pos, key=None):
        value = value.strip()
        found_values.add(value)
        findings.add(rule, conf, cat, value, reason, file_rel, text,
                     pos, end_pos, key=key)

    # 1. Known high-signal secret formats (run on every file).
    for rule, conf, cat, pat, reason in KNOWN_PATTERNS:
        for m in re.finditer(pat, text):
            val = m.group(1) if m.groups() else m.group(0)
            record(rule, conf, cat, val, reason, m.start(), m.end())
            if rule == "sentry_dsn":
                findings.config_urls.add(val)

    # Locale/translation bundles are usually huge string tables; skip broad
    # heuristic rules there to keep triage fast and low-noise (known patterns
    # above still apply).
    if is_locale:
        return

    # 2/4. Secret-ish assignments and config URLs, via keyword-first scan.
    pos = 0
    n = len(text)
    covered_until = 0
    for m in KEYWORD_RE.finditer(text):
        if m.start() < covered_until:
            continue
        ks = m.start()
        limit = max(0, ks - 80)
        while ks > limit and text[ks - 1] in KEY_NAME_CHARS:
            ks -= 1
        ke = m.end()
        limit_end = min(n, ke + 80)
        while ke < limit_end and text[ke] in KEY_NAME_CHARS:
            ke += 1
        quote_before = text[ks - 1] if ks > 0 and text[ks - 1] in "\"'`" else None
        key_start = ks - 1 if quote_before else ks
        key_end = ke
        if quote_before and key_end < n and text[key_end] == quote_before:
            key_end += 1
        i = key_end
        while i < n and text[i].isspace():
            i += 1
        if i >= n or text[i] not in ":=":
            continue
        i += 1
        while i < n and text[i].isspace():
            i += 1
        if i >= n or text[i] not in "\"'`":
            continue
        q = text[i]
        val_start = i
        j = i + 1
        while j < n and j - val_start <= 302:
            c = text[j]
            if c == "\\" and j + 1 < n:
                j += 2
                continue
            if c == q or c == "\n":
                break
            j += 1
        if j >= n or text[j] != q:
            continue
        key = text[key_start:key_end].strip("\"'`: ")
        val = text[val_start + 1:j]
        is_secret_key = bool(SECRET_KEY_RE.search(key))
        is_config_key = bool(CONFIG_KEY_RE.search(key))
        handled = False
        if is_secret_key:
            if meaningful_value(val, key):
                k_low = key.lower()
                if "csrf" in k_low or "xsrf" in k_low:
                    conf, cat = "low", "session-token"
                    reason = "CSRF/XSRF token (client-visible by design; confirm scope)"
                elif any(s in k_low for s in (
                        "secret", "private", "api_key", "apikey", "api-key",
                        "access_key", "access-key", "password", "passwd", "pwd",
                        "credential", "webhook", "sdk_key", "sdk-key",
                        "consumer_key", "consumer-key", "auth_token", "auth-token",
                        "access_token", "access-token", "refresh_token")):
                    conf, cat = "medium", "credential-config"
                    reason = f"Secret-like config field '{key}' has a literal value"
                elif any(s in k_low for s in ("token", "client_id", "client-id",
                                              "tenant_id", "tenant-id", "app_id",
                                              "app-id", "dsn", "authorization")):
                    conf, cat = "low", "credential-config"
                    reason = f"Token/config-like field '{key}' has a literal value"
                else:
                    conf, cat = "low", "credential-config"
                    reason = f"Config-like field '{key}' has a literal value"
                record("literal_config_value", conf, cat, val, reason,
                       val_start, j + 1, key=key)
                handled = True
        if is_config_key and not handled:
            u = clean_url(val)
            if re.match(r"(?i)^https?://", u):
                findings.config_urls.add(u)
                record("config_endpoint_url", "low", "internal-intel", u,
                       f"Endpoint/config field '{key}' reveals a base URL/host",
                       val_start, j + 1, key=key)
                handled = True
        if handled:
            covered_until = j + 1

    # 3. ALL_CAPS env-style assignments.
    for m in ENV_ASSIGN_RE.finditer(text):
        key = m.group("key")
        if not ENV_KEY_RE.search(key):
            continue
        val = m.group("v1") or m.group("v2") or m.group("v3") or ""
        if not meaningful_value(val, key):
            continue
        record("env_literal_value", "medium", "env-config", val,
               f"Environment-style name '{key}' assigned a literal value",
               m.start(), m.end(), key=key)

    # 5. Internal-looking hosts in URLs.
    for m in URL_RE.finditer(text):
        u = clean_url(m.group(0))
        try:
            host = (urllib.parse.urlsplit(u).hostname or "").lower()
        except Exception:
            continue
        if not host:
            continue
        host_only = host
        if host_only == base_host:
            continue
        labels = host_only.split(".")[:-1]  # ignore TLD label itself
        strong = bool(PRIVATE_IP_RE.match(host_only) or
                      STRONG_INTERNAL_HOST_RE.search(host_only) or
                      host_only.endswith(".local"))
        weak = any(INTERNAL_HOST_LABEL_RE.search(lab) for lab in labels)
        if strong or weak:
            findings.internal_hosts.add(host_only)
            record("internal_host", "medium" if strong else "low",
                   "internal-intel", host_only,
                   "URL uses an internal/staging/private-looking hostname",
                   m.start(), m.end())

    # 6. Environment variable references (collected as leads, not findings).
    for m in ENV_REF_RE.finditer(text):
        findings.add_env_ref(m.group(1), file_rel, text, m.start())

    # 7. Inline JSON/config script blocks (HTML-ish files).
    if path.lower().endswith((".html", ".htm")):
        for m in INLINE_CONFIG_RE.finditer(text):
            attrs, body = m.group(1), m.group(2)
            tm = re.search(r"""(?i)type\s*=\s*["']([^"']+)["']""", attrs)
            stype = tm.group(1) if tm else ""
            if not (stype or re.search(r"(?i)__[A-Z0-9_]*CONFIG|[A-Z0-9_]+_STATE", attrs)):
                continue
            if ("json" not in stype.lower() and "config" not in stype.lower() and
                    not re.search(r"(?i)__\w+", attrs)):
                continue
            interesting = []
            try:
                data = json.loads(body.strip())

                def walk(obj, prefix=""):
                    if isinstance(obj, dict):
                        for k, v in obj.items():
                            name = f"{prefix}.{k}" if prefix else str(k)
                            if re.search(r"(?i)key|secret|token|password|dsn|"
                                         r"environment|release|url|host|tenant|"
                                         r"customer|site|feature|tracking|analytics",
                                         str(k)):
                                if isinstance(v, (str, int, float, bool)):
                                    sv = str(v)
                                    interesting.append(
                                        f"{name}={sv[:120]}")
                            walk(v, name)
                    elif isinstance(obj, list):
                        for i, v in enumerate(obj[:20]):
                            walk(v, f"{prefix}[{i}]")

                walk(data)
            except Exception:
                pass
            ln, _ = line_col(text, m.start())
            findings.inline_configs.append({
                "file": file_rel, "line": ln, "type": stype or "unknown",
                "bytes": len(body), "interesting_values": interesting[:40],
            })

    # 8. Source map references.
    for m in SOURCE_MAP_RE.finditer(text):
        ref = clean_url(m.group(1))
        if not ref or ref.startswith("data:"):
            continue
        findings.source_maps.add(ref)
        record("source_map_ref", "low", "debug-artifact", ref,
               "Source map reference found (may expose original source)",
               m.start(), m.end())

    # 9. High-entropy quoted strings near a key-ish context, as a fallback.
    seen_entropy = set()
    for m in ENTROPY_STR_RE.finditer(text):
        val = m.group(1)
        if val in seen_entropy or val in found_values:
            continue
        if val in findings.values:
            continue
        seen_entropy.add(val)
        if len(val) < 24 or len(set(val)) < 12:
            continue
        ent = shannon_entropy(val)
        if ent < 4.2:
            continue
        before = text[max(0, m.start() - 90):m.start()]
        if not re.search(
                r"""(?i)(?:key|secret|token|password|credential|auth|dsn|webhook|sdk|client)["']?\s*[:=]\s*$""",
                before):
            continue
        if val.lower() in PLACEHOLDER_WORDS:
            continue
        record("high_entropy_value", "low", "entropy-candidate", val,
               f"High-entropy string (entropy {ent:.2f}) after a key-like name",
               m.start(), m.end())
        if len(seen_entropy) >= 200:
            break


def collect_scan_files(root, out_dir):
    root = os.path.abspath(root)
    out_abs = os.path.abspath(out_dir) if out_dir else None
    # Only exclude the output directory when it is nested inside the scan root
    # (URL capture mode scans its own output directory).
    nested_out = out_abs if (out_abs and out_abs != root) else None
    files = []
    for dirpath, dirs, names in os.walk(root):
        dirs[:] = [
            d for d in dirs
            if d not in (".git", "node_modules", ".bctl", "target")
        ]
        if nested_out:
            absdp = os.path.abspath(dirpath)
            if absdp == nested_out or absdp.startswith(nested_out + os.sep):
                dirs[:] = []
                continue
        for name in names:
            p = os.path.join(dirpath, name)
            if nested_out and (os.path.abspath(p).startswith(nested_out + os.sep)):
                continue
            if name in ("findings.json", "report.md", "_fetch-log.json"):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext and ext not in TEXT_EXTS:
                continue
            if not ext and "." in name and not name.startswith("."):
                continue
            files.append(p)
    return sorted(files)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def build_report(findings, out_dir, base_url, scan_root, extra):
    items = list(findings.items.values())
    known_values = {
        f["value"] for f in items
        if f["confidence"] == "high" and f["rule"] != "literal_config_value"
    }
    filtered = []
    for f in items:
        if (f["rule"] in ("literal_config_value", "env_literal_value") and
                f["value"] in known_values):
            continue
        f["files"] = sorted(f["files"])
        f["file_count"] = len(f["files"])
        f["files"] = f["files"][:20]
        filtered.append(f)
    order = {"high": 0, "medium": 1, "low": 2}
    filtered.sort(key=lambda f: (
        order.get(f["confidence"], 9),
        f["rule"] in ("high_entropy_value", "config_endpoint_url"),
        -f["file_count"], -f["count"], f["rule"], f["value"]))

    response_files = [
        f for f in findings.files_scanned
        if f.startswith("responses/") and
        not f.lower().endswith((".js", ".css", ".map"))
    ]
    summary = {
        "base_url": base_url,
        "scan_root": scan_root,
        "files_scanned": len(findings.files_scanned),
        "response_files_scanned": len(response_files),
        "bytes_scanned": findings.bytes_scanned,
        "findings": len(filtered),
        "by_confidence": dict(Counter(f["confidence"] for f in filtered)),
        "by_category": dict(Counter(f["category"] for f in filtered)),
        "inline_config_blobs": len(findings.inline_configs),
        "source_map_refs": len(findings.source_maps),
        "env_var_refs": len(findings.env_refs),
        "config_or_internal_urls": len(findings.config_urls | findings.internal_hosts),
        "extra": extra,
    }
    with open(os.path.join(out_dir, "findings.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "findings": filtered,
                   "inline_configs": findings.inline_configs,
                   "env_refs": dict(findings.env_refs),
                   "source_map_refs": sorted(findings.source_maps),
                   "config_urls": sorted(findings.config_urls),
                   "internal_hosts": sorted(findings.internal_hosts)},
                  f, indent=2)

    lines = []
    lines.append("# Sensitive-data triage report")
    lines.append("")
    if base_url:
        lines.append(f"- Target: `{base_url}`")
    if scan_root:
        lines.append(f"- Scanned: `{scan_root}`")
    lines.append(f"- Files scanned: {len(findings.files_scanned)} "
                 f"({findings.bytes_scanned / 1024 / 1024:.2f} MB)")
    bc = summary["by_confidence"]
    lines.append(f"- Candidate findings: {len(filtered)} "
                 f"(high: {bc.get('high', 0)}, medium: {bc.get('medium', 0)}, "
                 f"low: {bc.get('low', 0)})")
    lines.append("- Heuristic triage only: verify each value and whether it is "
                 "intended to be public before reporting it as a vulnerability.")
    lines.append("")

    def render_group(title, level):
        group = [f for f in filtered if f["confidence"] == level]
        if not group:
            return
        lines.append(f"## {title}")
        lines.append("")
        for f in group:
            key = f" / key `{f['key']}`" if f.get("key") else ""
            lines.append(f"### [{f['category']}] {f['rule']}{key}")
            lines.append(f"- Value: `{f['value']}`")
            lines.append(f"- Why: {f['reason']}")
            lines.append(f"- Seen: {f['count']}x in {f['file_count']} file(s)")
            for occ in f["occurrences"][:5]:
                lines.append(f"  - `{occ['file']}:{occ['line']}:{occ['col']}` — "
                             f"`{occ['snippet']}`")
            if f["count"] > len(f["occurrences"][:5]):
                lines.append("  - ... more occurrences in findings.json")
            lines.append("")

    render_group("High-confidence candidates", "high")
    render_group("Medium-confidence candidates / areas to verify", "medium")
    render_group("Low-confidence leads / expected public client values", "low")

    lines.append("## Areas to dig deeper")
    lines.append("")
    if response_files:
        lines.append("### Captured API / non-asset response files scanned")
        for f in sorted(response_files)[:60]:
            lines.append(f"- `{f}`")
        lines.append("")
    if findings.inline_configs:
        lines.append("### Inline config/state blobs")
        for c in findings.inline_configs[:20]:
            lines.append(f"- `{c['file']}:{c['line']}` type=`{c['type']}` "
                         f"bytes={c['bytes']}")
            if c.get("interesting_values"):
                lines.append("  - interesting values: " +
                             "; ".join(f"`{x}`" for x in
                                       c["interesting_values"][:12]))
        lines.append("")
    if findings.source_maps:
        lines.append("### Source map references")
        for u in sorted(findings.source_maps)[:30]:
            lines.append(f"- `{u}`")
        lines.append("")
    if findings.env_refs:
        lines.append("### Environment variable references")
        top_env = sorted(findings.env_refs.items(),
                         key=lambda kv: (-kv[1]["count"], kv[0]))[:30]
        for var, info in top_env:
            ex = info["examples"][0] if info["examples"] else {}
            loc = (f" — `{ex.get('file')}:{ex.get('line')}`" if ex else "")
            lines.append(f"- `{var}` ({info['count']}x){loc}")
        lines.append("")
    cfg_urls = sorted(findings.config_urls)
    if cfg_urls:
        lines.append("### Config/endpoint URLs")
        for u in cfg_urls[:40]:
            lines.append(f"- `{u}`")
        lines.append("")
    if findings.internal_hosts:
        lines.append("### Internal/private-looking hosts")
        for h in sorted(findings.internal_hosts)[:40]:
            lines.append(f"- `{h}`")
        lines.append("")
    if extra.get("network_endpoints"):
        lines.append("### Observed network requests (sample)")
        for u in extra["network_endpoints"][:60]:
            lines.append(f"- `{u}`")
        lines.append("")

    lines.append("## Suggested follow-up")
    lines.append("")
    lines.append("- Open each high/medium value in its source file and inspect "
                 "surrounding config/code; determine whether the value is a "
                 "client-public identifier or a privileged credential.")
    lines.append("- Check where flagged values/endpoints are used, whether the "
                 "endpoint enforces server-side auth, and whether the value "
                 "grants write/admin/tenant access.")
    lines.append("- Inspect captured API responses and inline config blobs for "
                 "extra internal identifiers, feature flags, origins, and "
                 "role/permission data.")
    lines.append("- Treat source map refs and env-var references as expansion "
                 "leads; fetch/check them with the same scope rules as the site.")
    lines.append("")

    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return summary, filtered


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", default="sensitive")
    ap.add_argument("--url", help="URL to capture with bctl before scanning")
    ap.add_argument("--scan-dir", help="Existing directory to scan (no browser)")
    ap.add_argument("--out", required=True, help="Output directory")
    ap.add_argument("--start", action="store_true",
                    help="Start isolated headless bctl session if not running")
    ap.add_argument("--wait-ms", type=int, default=4000)
    ap.add_argument("--include-cross-origin", action="store_true")
    ap.add_argument("--include-locales", action="store_true",
                    help="Fetch referenced locale/translation asset bundles too")
    ap.add_argument("--max-assets", type=int, default=80)
    ap.add_argument("--max-response-mb", type=int, default=25)
    args = ap.parse_args()

    if not args.url and not args.scan_dir:
        ap.error("provide --url or --scan-dir")

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    scan_root = None
    base_url = args.url or ""
    extra = {}
    if args.url:
        if args.start and not session_running(args.session):
            bctl(args.session, "start", "--isolated", "--headless")
        base_url, meta, network = capture_page(
            args.session, out, args.url, args.wait_ms,
            args.include_cross_origin, args.max_assets,
            args.max_response_mb, args.include_locales)
        scan_root = out
        # Collect a sample of observed endpoint paths for deeper investigation.
        endpoints = []
        for n in network:
            u = n.get("url") or ""
            if u and urllib.parse.urlsplit(u).netloc.lower() == \
                    urllib.parse.urlsplit(base_url).netloc.lower():
                path = urllib.parse.urlsplit(u).path
                if path and path not in ("/",) and path not in endpoints:
                    endpoints.append(path)
        extra["network_endpoints"] = endpoints[:200]
        extra["page_title"] = meta.get("title")
    if args.scan_dir:
        scan_root = os.path.abspath(args.scan_dir)
        meta_path = os.path.join(scan_root, "raw", "page-meta.json")
        if os.path.exists(meta_path):
            try:
                meta = json.load(open(meta_path))
                if not base_url:
                    base_url = meta.get("url") or ""
                extra.setdefault("page_title", meta.get("title"))
            except Exception:
                pass
        net_path = os.path.join(scan_root, "raw", "network.json")
        if os.path.exists(net_path) and "network_endpoints" not in extra:
            try:
                network = json.load(open(net_path))
                if not base_url and network:
                    base_url = network[0].get("url") or ""
                host = urllib.parse.urlsplit(base_url).netloc.lower()
                endpoints = []
                for n in network:
                    u = n.get("url") or ""
                    if (u and urllib.parse.urlsplit(u).netloc.lower() == host
                            and urllib.parse.urlsplit(u).path not in ("", "/")):
                        path = urllib.parse.urlsplit(u).path
                        if path not in endpoints:
                            endpoints.append(path)
                extra["network_endpoints"] = endpoints[:200]
            except Exception:
                pass

    base_host = urllib.parse.urlsplit(base_url).netloc.lower() if base_url else ""
    roots = [scan_root]
    if args.url and args.scan_dir:
        roots.append(os.path.abspath(args.scan_dir))

    findings = Findings()
    seen_paths = set()
    for root in roots:
        for path in collect_scan_files(root, out):
            rp = os.path.realpath(path)
            if rp in seen_paths:
                continue
            seen_paths.add(rp)
            try:
                file_rel = os.path.relpath(path, root)
            except Exception:
                file_rel = path
            scan_text_file(path, file_rel, findings, base_host)

    summary, filtered = build_report(findings, out, base_url, scan_root, extra)
    print(json.dumps(summary, indent=2))
    print(f"report: {os.path.join(out, 'report.md')}")
    print(f"findings: {os.path.join(out, 'findings.json')}")


if __name__ == "__main__":
    main()
