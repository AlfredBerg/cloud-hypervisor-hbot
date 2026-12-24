#!/usr/bin/env python3
"""Capture a page with bctl and extract all URL-like references.

Target-agnostic helper. Captures the live DOM/network, downloads same-origin
JS/CSS/JSON/source-map assets (including bundles only mentioned in configs),
and extracts absolute URLs, protocol-relative URLs, paths, templates and hosts.
"""

import argparse
import hashlib
import html as htmlmod
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

# ---------------------------------------------------------------------------
# bctl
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
# String / URL extraction
# ---------------------------------------------------------------------------

EXCLUDED_SCHEMES = {"data", "javascript", "blob"}
OPAQUE_SCHEMES = {
    "mailto", "tel", "urn", "file", "ftp", "ftps", "sftp", "ssh", "git",
    "ws", "wss", "irc", "ldap", "ldaps", "news", "nntp", "rtsp", "sip",
    "sips", "smb", "svn", "webcal", "geo", "magnet", "about", "chrome",
    "chrome-extension", "view-source", "market", "bitcoin",
}
HOST_HINT_RE = re.compile(
    r"""(?is)["']?(?:host|hostname|domain|origin|base_?url|api_?url|api_?host|"""
    r"""server|endpoint)["']?\s*[:=]\s*["'`]([^"'`\s]{3,300})["'`]""")
SCHEME_URL_RE = re.compile(
    r"""(?i)\b[A-Za-z][A-Za-z0-9+.-]*://[^\s"'`<>\\]+""")
CSS_URL_RE = re.compile(r"""(?is)url\(\s*(["']?)([^"')]+)\1\s*\)""")
CSS_IMPORT_RE = re.compile(r"""(?is)@import\s+(?:url\(\s*)?(["'])([^"']+)\1""")
SOURCE_MAP_RE = re.compile(
    r"""(?m)(?://[#@]\s*sourceMappingURL=|/\*[#@]\s*sourceMappingURL=)\s*([^\s*]+)""")
MIME_RE = re.compile(
    r"(?i)^(?:application|text|image|video|audio|font|multipart|message|"
    r"model|chemical|x-|font)/")
ASSET_EXT_RE = re.compile(r"(?i)\.(?:m?js|css|json|map|wasm)$")
PATH_BAD = set("\\^|*<>`\"'\r\n\t")

# Full IANA TLD list (bundled next to this script) so bare-host detection does
# not depend on a small hardcoded regex subset.
_TLD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "tlds-alpha-by-domain.txt")
try:
    with open(_TLD_FILE, encoding="utf-8") as _f:
        VALID_TLDS = {
            line.strip().lower() for line in _f
            if line.strip() and not line.startswith("#")
        }
except OSError:
    VALID_TLDS = set()


def valid_tld(label):
    lab = label.rstrip(".").lower()
    if lab in VALID_TLDS:
        return True
    if not VALID_TLDS:
        return len(lab) >= 2 and any(ch.isalpha() for ch in lab)
    try:
        return lab.encode("idna").decode("ascii") in VALID_TLDS
    except Exception:
        return False


def unescape_js(s):
    s = s.replace("\\/", "/")
    s = re.sub(r"\\u\{([0-9a-fA-F]+)\}",
               lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"\\u([0-9a-fA-F]{4})",
               lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"\\x([0-9a-fA-F]{2})",
               lambda m: chr(int(m.group(1), 16)), s)
    return htmlmod.unescape(s)


def read_template(text, i):
    """Read a backtick template starting after the opening `, supporting nested ${...}."""
    n = len(text)
    buf = []
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            buf.append(text[i:i + 2])
            i += 2
            continue
        if ch == "`":
            return "".join(buf), i + 1
        if ch == "$" and i + 1 < n and text[i + 1] == "{":
            buf.append("${")
            i += 2
            depth = 1
            while i < n and depth:
                x = text[i]
                if x in "'\"":
                    q = x
                    buf.append(x)
                    i += 1
                    while i < n:
                        y = text[i]
                        buf.append(y)
                        i += 1
                        if y == "\\" and i < n:
                            buf.append(text[i])
                            i += 1
                        elif y == q or y in "\n\r":
                            break
                elif x == "`":
                    sub, j = read_template(text, i + 1)
                    buf.append("`" + sub + "`")
                    i = j
                elif x == "{":
                    depth += 1
                    buf.append(x)
                    i += 1
                elif x == "}":
                    depth -= 1
                    buf.append(x)
                    i += 1
                else:
                    buf.append(x)
                    i += 1
            continue
        buf.append(ch)
        i += 1
    return "".join(buf), i


def looks_like_object_key(text, pos):
    """True if the next non-space char after a string is ':'."""
    n = len(text)
    while pos < n and text[pos] in " \t":
        pos += 1
    return pos < n and text[pos] == ":"


REGEX_PREV = set("=(:,[!&|?{};+-*%<>~^")
REGEX_KEYWORDS = {
    "return", "case", "throw", "typeof", "void", "delete", "in", "of",
    "new", "yield", "await", "else", "do",
}


def iter_strings(text):
    """Yield (contents, is_object_key) for JS/CSS/HTML-ish string literals.

    Skips JS comments and regex literals so quotes inside them do not desync
    the scanner; backtick templates may contain nested ${...} expressions.
    """
    i, n = 0, len(text)
    prev = ""          # previous significant char or "word"/"regex"
    last_word = ""
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
            continue
        if c == "/" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "/" and (i == 0 or text[i - 1] != ":"):
                j = text.find("\n", i + 2)
                i = n if j == -1 else j + 1
                continue
            if nxt == "*":
                j = text.find("*/", i + 2)
                i = n if j == -1 else j + 2
                continue
            # Heuristic regex literal vs division
            can_regex = (prev == "" or
                         (len(prev) == 1 and prev in REGEX_PREV) or
                         (prev == "word" and last_word in REGEX_KEYWORDS))
            if can_regex:
                j = i + 1
                in_class = False
                while j < n:
                    ch = text[j]
                    if ch == "\\":
                        j += 2
                        continue
                    if ch == "[":
                        in_class = True
                    elif ch == "]":
                        in_class = False
                    elif ch == "/" and not in_class:
                        j += 1
                        while j < n and text[j].isalpha():
                            j += 1
                        break
                    elif ch in "\n\r":
                        break
                    j += 1
                i = j
                prev, last_word = "regex", ""
                continue
            i += 1
            prev, last_word = "/", ""
            continue
        if c in "'\"":
            j = i + 1
            buf = []
            closed = False
            while j < n:
                ch = text[j]
                if ch == "\\" and j + 1 < n:
                    buf.append(text[j:j + 2])
                    j += 2
                    continue
                if ch == c:
                    closed = True
                    j += 1
                    break
                if ch in "\n\r":
                    break
                buf.append(ch)
                j += 1
            if closed:
                yield "".join(buf), looks_like_object_key(text, j)
            i = j
            prev, last_word = "char", ""
            continue
        if c == "`":
            val, j = read_template(text, i + 1)
            yield val, looks_like_object_key(text, j)
            i = j
            prev, last_word = "char", ""
            continue
        if c.isalpha() or c in "_$":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "_$"):
                j += 1
            last_word = text[i:j]
            prev = "word"
            i = j
            continue
        prev, last_word = c, ""
        i += 1


def clean_url(u):
    u = htmlmod.unescape(u.strip())
    while u and u[-1] in ".,;":
        u = u[:-1]
    for o, c in (("(", ")"), ("[", "]"), ("{", "}")):
        while u.endswith(c) and u.count(c) > u.count(o):
            u = u[:-1]
    return u


def valid_host(host, require_domain=False):
    """Validate a host/authority without relying on a fixed TLD list."""
    host = host.strip()
    if "@" in host:
        host = host.rsplit("@", 1)[1]
    if host.startswith("["):
        end = host.find("]")
        if end == -1:
            return False
        rest = host[end + 1:]
        if rest and not (rest.startswith(":") and rest[1:].isdigit()):
            return False
        try:
            ipaddress.IPv6Address(host[1:end])
            return True
        except ValueError:
            return False
    if host.count(":") == 1:
        h, port = host.rsplit(":", 1)
        if port.isdigit():
            host = h
    if not host:
        return False
    if host.lower() == "localhost":
        return not require_domain or True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    host = host.rstrip(".")
    if not host or len(host) > 253:
        return False
    labels = host.split(".")
    if require_domain and len(labels) < 2:
        return False
    for lab in labels:
        if not lab or len(lab) > 63 or lab.startswith("-") or lab.endswith("-"):
            return False
        if not all(ch.isalnum() or ch == "-" for ch in lab):
            return False
    if len(labels) > 1:
        tld = labels[-1]
        if not (tld.lower().startswith("xn--") or
                (len(tld) >= 2 and any(ch.isalpha() for ch in tld))):
            return False
    return True


def valid_pathish(s, allow_empty=False):
    if not s:
        return allow_empty
    if len(s) > 4000 or any(ch.isspace() or ord(ch) < 0x20 for ch in s):
        return False
    if any(ch in PATH_BAD for ch in s):
        return False
    if "(?" in s or "(?<" in s:  # regex lookaround noise
        return False
    if MIME_RE.match(s):
        return False
    return True


def classify_string(raw, source, add, allow_host=True):
    s = unescape_js(raw).strip()
    if not s or len(s) > 4000:
        return

    if s.startswith("//") and not s.startswith("///"):
        authority = re.split(r"[/?#]", s[2:], maxsplit=1)[0]
        if authority and ("{" in authority or valid_host(authority)):
            add(clean_url("https:" + s), "protocol-relative", source)
        return

    # scheme://... (any RFC scheme)
    m = re.match(r"(?i)^([A-Za-z][A-Za-z0-9+.-]*):", s)
    if m and "://" in s.split("?", 1)[0].split("#", 1)[0][:80]:
        scheme = m.group(1).lower()
        if scheme in EXCLUDED_SCHEMES:
            return
        authority = re.split(r"[/?#]", s.split("://", 1)[1], maxsplit=1)[0]
        if ((authority == "" and scheme == "file") or
                "{" in authority or valid_host(authority)):
            add(clean_url(s), "absolute", source)
        return

    # Bare host (including port / IDN / IPv4 / IPv6), validated against the
    # full IANA TLD list rather than a fixed regex subset.
    if allow_host and "/" not in s and "@" not in s:
        host = s.rstrip(".")
        base = re.sub(r":\d+$", "", host)
        if base.startswith("[") and valid_host(host):
            add(host, "host", source)
            return
        if base.lower() == "localhost":
            add(host, "host", source)
            return
        if "." in base:
            try:
                if isinstance(ipaddress.ip_address(base), ipaddress.IPv4Address):
                    add(host, "host", source)
                    return
            except ValueError:
                pass
        if valid_host(host, require_domain=True):
            labels = base.split(".")
            if valid_tld(labels[-1]):
                add(host, "host", source)
                return

    # Opaque scheme URI/URL (mailto:, tel:, urn:, etc.)
    if m:
        scheme_raw = m.group(1)
        scheme = scheme_raw.lower()
        rest = s[len(scheme_raw) + 1:]
        if (scheme in EXCLUDED_SCHEMES or scheme_raw != scheme or
                len(scheme) < 2 or "." in scheme or not rest):
            return
        if scheme in OPAQUE_SCHEMES and valid_pathish(s):
            add(clean_url(s), "scheme", source)
        return

    if s.startswith("/") and not s.startswith("//"):
        if s not in ("/*", "*/") and valid_pathish(s):
            add(s, "root-relative", source)
        return
    if s.startswith(("./", "../")):
        if valid_pathish(s):
            add(s, "relative", source)
        return
    if s.startswith("?") and len(s) > 1:
        if valid_pathish(s):
            add(s, "relative", source)
        return
    if s.startswith("#/") or s.startswith("#!"):
        if valid_pathish(s):
            add(s, "hash", source)
        return
    if "/" in s and valid_pathish(s):
        if not (s.startswith("$") and not s.startswith("${")):
            add(s, "relative", source)


def scan_text(text, source, add):
    """Extract URL-like values; returns (candidate_values, source_maps)."""
    values, source_maps = set(), set()

    for m in SCHEME_URL_RE.finditer(text):
        u = clean_url(m.group(0))
        if "${" not in u:
            classify_string(u, source, add)
            values.add(u)

    for raw, _is_key in iter_strings(text):
        s = unescape_js(raw).strip()
        if not s or len(s) > 4000:
            continue
        if not (s.startswith(("/", "./", "../", "?", "#/", "#!", "//")) or
                ":" in s or "/" in s or "." in s):
            continue
        classify_string(raw, source, add, allow_host=False)
        if "/" in s or re.search(r"\.(?:m?js|css|json|map|wasm)(?:[?#]|$)", s, re.I):
            values.add(s)

    for m in CSS_URL_RE.finditer(text):
        val = m.group(2).strip()
        classify_string(val, source, add, allow_host=False)
        values.add(val)
    for m in CSS_IMPORT_RE.finditer(text):
        val = m.group(2).strip()
        classify_string(val, source, add, allow_host=False)
        values.add(val)
    # Generic HTML attribute values (also catches unquoted-ish attributes).
    for m in re.finditer(
        r"""(?is)\b(?:href|src|action|formaction|poster|data-url|content)\s*=\s*(["']?)([^\s"'<>]+)\1""",
        text,
    ):
        val = m.group(2).strip()
        classify_string(val, source, add, allow_host=False)
        values.add(val)
    for m in HOST_HINT_RE.finditer(text):
        classify_string(m.group(1), source, add, allow_host=True)
    for m in SOURCE_MAP_RE.finditer(text):
        sm = clean_url(m.group(1))
        if sm and not sm.startswith("data:"):
            source_maps.add(sm)

    return values, source_maps


def scan_json_text(text, source, add):
    """Parse a JSON document and classify values (keys are not hosts)."""
    try:
        data = json.loads(text)
    except Exception:
        return

    def walk(v):
        if isinstance(v, str):
            classify_string(v, source, add, allow_host=True)
        elif isinstance(v, dict):
            for k, val in v.items():
                if isinstance(k, str):
                    classify_string(k, source, add, allow_host=False)
                walk(val)
        elif isinstance(v, list):
            for val in v:
                walk(val)

    walk(data)


def scan_inline_json_scripts(html_text, source, add):
    for m in re.finditer(
        r"""(?is)<script[^>]*type\s*=\s*["']([^"']*json[^"']*)["'][^>]*>(.*?)</script>""",
        html_text,
    ):
        scan_json_text(m.group(2), source, add)


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------

def is_asset_url(u):
    if not u or "${" in u or "{" in u:
        return False
    return bool(ASSET_EXT_RE.search(urllib.parse.urlsplit(u).path))


def asset_candidates(values, source_maps, base_url, base_host,
                     allow_cross_origin=False):
    found = set()

    def consider(c, allow_bare=False):
        if not c or len(c) > 500 or any(ch in c for ch in " \t\r\n"):
            return
        if c.startswith(("?", "#", "data:", "blob:", "javascript:", "mailto:", "tel:")):
            return
        if "\\" in c or "${" in c or "{" in c:
            return
        if not allow_bare and "/" not in c and not re.match(r"^[a-z]+://", c, re.I):
            return
        u = urllib.parse.urldefrag(urllib.parse.urljoin(base_url, c))[0]
        p = urllib.parse.urlsplit(u)
        if p.scheme not in ("http", "https"):
            return
        if not allow_cross_origin and p.netloc.lower() != base_host:
            return
        if is_asset_url(u):
            found.add(u)

    for v in values:
        consider(v)
    for sm in source_maps:
        consider(sm, allow_bare=True)
    return found


def asset_dest(assets_dir, url):
    p = urllib.parse.urlsplit(url)
    path = re.sub(r"[^A-Za-z0-9._/@=-]", "_", p.path.lstrip("/") or "index")
    if p.query:
        path += "__q_" + re.sub(r"[^A-Za-z0-9._=-]", "_", p.query)[:80]
    host = re.sub(r"[^A-Za-z0-9.-]", "_", p.netloc)
    return os.path.join(assets_dir, host, path)


def write_list(path, values):
    with open(path, "w", encoding="utf-8") as f:
        for v in sorted(set(values)):
            f.write(v + "\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", default="default")
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", action="store_true",
                    help="start isolated headless session if not running")
    ap.add_argument("--open", dest="open_url")
    ap.add_argument("--wait-ms", type=int, default=4000)
    ap.add_argument("--include-cross-origin", action="store_true")
    ap.add_argument("--max-assets", type=int, default=200)
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    raw_dir, assets_dir, urls_dir = (
        os.path.join(out, "raw"), os.path.join(out, "assets"),
        os.path.join(out, "urls"))
    for d in (raw_dir, assets_dir, urls_dir):
        os.makedirs(d, exist_ok=True)

    if args.start and not session_running(args.session):
        bctl(args.session, "start", "--isolated", "--headless")
    if args.open_url:
        bctl(args.session, "open", args.open_url)
        if args.wait_ms > 0:
            time.sleep(args.wait_ms / 1000.0)

    # Capture page state
    page_html = bctl_eval(args.session, "document.documentElement.outerHTML")
    with open(os.path.join(raw_dir, "page.html"), "w", encoding="utf-8") as f:
        f.write(page_html)
    net_raw = bctl(args.session, "network", "--limit", "500")
    with open(os.path.join(raw_dir, "network.json"), "w", encoding="utf-8") as f:
        f.write(net_raw)
    try:
        network = json.loads(net_raw)
    except Exception:
        network = []
    with open(os.path.join(raw_dir, "console.txt"), "w", encoding="utf-8") as f:
        f.write(bctl(args.session, "console", "--limit", "200", check=False))
    meta = bctl_eval_json(args.session, """JSON.stringify({
      url: location.href, title: document.title,
      scripts: [...document.scripts].map(s => s.src || null).filter(Boolean),
      links: [...document.querySelectorAll('link')].map(l => l.href),
      iframes: [...document.querySelectorAll('iframe')].map(f => f.src),
      resources: performance.getEntriesByType('resource').map(r => r.name)
    })""")
    with open(os.path.join(raw_dir, "page-meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    base_url = meta.get("url") or args.open_url or ""
    base_host = urllib.parse.urlsplit(base_url).netloc.lower()

    entries = {}

    def add(url, kind, source):
        if not url:
            return
        e = entries.setdefault(url, {"url": url, "kinds": set(), "sources": set()})
        e["kinds"].add(kind)
        e["sources"].add(source)

    html_values, html_maps = scan_text(page_html, "raw/page.html", add)
    scan_inline_json_scripts(page_html, "raw/page.html", add)
    for n in network:
        if n.get("url"):
            add(n["url"], "observed-network", "raw/network.json")
    for r in meta.get("resources", []) or []:
        add(r, "observed-performance", "raw/page-meta.json")
    for key in ("scripts", "links", "iframes"):
        for u in meta.get(key, []) or []:
            if u:
                add(u, "observed-dom", "raw/page-meta.json")

    if not args.no_fetch:
        queue = {}

        def enqueue(u):
            if not u or "${" in u or "{" in u:
                return
            u = urllib.parse.urldefrag(urllib.parse.urljoin(base_url, u))[0]
            p = urllib.parse.urlsplit(u)
            if p.scheme not in ("http", "https"):
                return
            if not args.include_cross_origin and p.netloc.lower() != base_host:
                return
            if is_asset_url(u):
                queue.setdefault(u, None)

        for n in network:
            mime = (n.get("mime") or "").lower()
            typ = (n.get("type") or "").lower()
            if typ != "document" and (
                typ in ("script", "stylesheet") or
                any(x in mime for x in ("javascript", "css", "json"))
            ):
                enqueue(n.get("url"))
        for r in meta.get("resources", []) or []:
            enqueue(r)
        for key in ("scripts", "links"):
            for u in meta.get(key, []) or []:
                enqueue(u)
        for u in asset_candidates(html_values, html_maps, base_url, base_host,
                                  args.include_cross_origin):
            enqueue(u)

        log, seen, ok_count = [], set(), 0
        while queue and len(seen) < args.max_assets:
            url = next(iter(queue))
            queue.pop(url)
            if url in seen:
                continue
            seen.add(url)
            res = fetch_in_page(args.session, url)
            item = {"url": url, "status": res.get("status"),
                    "contentType": res.get("contentType", ""),
                    "bytes": len(res.get("text") or ""),
                    "ok": bool(res.get("ok")), "error": res.get("error")}
            log.append(item)
            if not res.get("ok"):
                continue
            ok_count += 1
            text = res.get("text") or ""
            dest = asset_dest(assets_dir, url)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8", errors="replace") as f:
                f.write(text)
            item["file"] = os.path.relpath(dest, out)
            item["sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
            values, maps = scan_text(text, "asset:" + url, add)
            if "json" in (res.get("contentType") or "").lower() or \
                    url.split("?")[0].endswith(".json"):
                scan_json_text(text, "asset:" + url, add)
            for u in asset_candidates(values, maps, url, base_host,
                                      args.include_cross_origin):
                if u not in seen:
                    enqueue(u)
        with open(os.path.join(assets_dir, "_fetch-log.json"), "w",
                  encoding="utf-8") as f:
            json.dump(log, f, indent=2)
        print(f"fetched {ok_count}/{len(log)} assets")

    # Finalize
    records = []
    for u, e in entries.items():
        if not u or len(u) > 4000 or any(ch.isspace() for ch in u):
            continue
        records.append({"url": u, "kinds": sorted(e["kinds"]),
                        "sources": sorted(e["sources"])})
    records.sort(key=lambda r: r["url"])
    with open(os.path.join(urls_dir, "urls.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2)

    def host_of(u):
        try:
            if u.startswith("//"):
                u = "https:" + u
            return (urllib.parse.urlsplit(u).hostname or "").lower()
        except Exception:
            return ""

    absolute = [r["url"] for r in records
                if "absolute" in r["kinds"] or "protocol-relative" in r["kinds"]]
    paths = [r["url"] for r in records
             if any(k in r["kinds"] for k in
                    ("root-relative", "relative", "hash", "scheme"))]
    resolved = set()
    for r in records:
        u = r["url"]
        if "absolute" in r["kinds"] or "protocol-relative" in r["kinds"]:
            resolved.add(("https:" + u) if u.startswith("//") else u)
        elif "root-relative" in r["kinds"]:
            try:
                resolved.add(urllib.parse.urljoin(base_url, u))
            except Exception:
                pass

    same_origin, external = [], []
    for u in resolved:
        h = host_of(u)
        (same_origin if h and h == urllib.parse.urlsplit(base_url).hostname else external).append(u)

    hosts = set()
    for r in records:
        u = r["url"]
        if "host" in r["kinds"]:
            hosts.add(u.split("/")[0])
        elif "absolute" in r["kinds"] or "protocol-relative" in r["kinds"]:
            h = host_of(u)
            if h and "{" not in h and valid_host(h):
                hosts.add(h)
    assets = [u for u in resolved if is_asset_url(u)]

    write_list(os.path.join(urls_dir, "all-urls.txt"), [r["url"] for r in records])
    write_list(os.path.join(urls_dir, "absolute-urls.txt"), absolute)
    write_list(os.path.join(urls_dir, "resolved-urls.txt"), resolved)
    write_list(os.path.join(urls_dir, "same-origin-urls.txt"), same_origin)
    write_list(os.path.join(urls_dir, "external-urls.txt"), external)
    write_list(os.path.join(urls_dir, "paths.txt"), paths)
    write_list(os.path.join(urls_dir, "domains.txt"), hosts)
    write_list(os.path.join(urls_dir, "assets.txt"), assets)

    counts = {}
    for r in records:
        for k in r["kinds"]:
            counts[k] = counts.get(k, 0) + 1
    summary = {
        "base_url": base_url, "session": args.session,
        "total_unique_urls": len(records),
        "absolute_or_protocol_relative": len(absolute),
        "resolved_urls": len(resolved),
        "same_origin_urls": len(set(same_origin)),
        "external_urls": len(set(external)),
        "paths": len(set(paths)),
        "domains": len(hosts),
        "asset_like_urls": len(assets),
        "kinds": counts,
    }
    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
