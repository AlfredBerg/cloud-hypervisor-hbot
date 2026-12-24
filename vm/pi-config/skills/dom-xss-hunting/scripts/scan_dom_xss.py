#!/usr/bin/env python3
"""Collect page scripts through bctl and flag DOM XSS sources/sinks.

Uses only bctl for browser HTTP; no direct network clients.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SOURCES = re.compile(
    r"location\.(?:search|hash|href|pathname|origin)"
    r"|document\.(?:referrer|URL|documentURI|cookie)"
    r"|window\.name|localStorage|sessionStorage"
    r"|postMessage|URLSearchParams|decodeURIComponent|new\s+URL\b"
)
SINKS = re.compile(
    r"innerHTML|outerHTML|insertAdjacentHTML|document\.write(?:ln)?\s*\("
    r"|eval\s*\(|setTimeout\s*\(|setInterval\s*\(|new\s+Function\s*\("
    r"|location\.(?:href|assign|replace)|\.src\s*="
    r"|\.href\s*=|createContextualFragment|\.html\s*\(|\.append\s*\("
)

COLLECT_JS = r"""
(async () => {
  const out = {url: location.href, title: document.title, scripts: []};
  let i = 0;
  for (const s of Array.from(document.scripts)) {
    const item = {index: i++, src: s.src || "", inline: !s.src, text: s.src ? "" : s.textContent};
    if (s.src) {
      try {
        const r = await fetch(s.src);
        item.text = r.ok ? await r.text() : "/* fetch status " + r.status + " */";
      } catch (e) {
        item.text = "/* fetch failed: " + e + " */";
      }
    }
    out.scripts.push(item);
  }
  return out;
})()
"""


def run_bctl(session, *args):
    proc = subprocess.run(
        ["bctl", "--session", session, *args],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr or proc.stdout)
        raise SystemExit(proc.returncode)
    return proc.stdout.strip()


def load_eval_json(raw):
    data = json.loads(raw)
    if isinstance(data, str):
        data = json.loads(data)
    return data


def scan_script(name, text):
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        src_hit = SOURCES.search(line)
        sink_hit = SINKS.search(line)
        if src_hit or sink_hit:
            kind = "source+sink" if src_hit and sink_hit else ("source" if src_hit else "sink")
            hits.append((kind, lineno, line.strip()[:240]))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", default="recon")
    ap.add_argument("--open", help="URL to navigate to first")
    ap.add_argument("--out", default="dom-xss-recon", help="directory for collected scripts")
    args = ap.parse_args()

    if args.open:
        run_bctl(args.session, "open", args.open)

    data = load_eval_json(run_bctl(args.session, "eval", COLLECT_JS))
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"URL:   {data['url']}")
    print(f"Title: {data['title']}\n")

    for item in data["scripts"]:
        label = item["src"] or f"inline#{item['index']}"
        text = item.get("text", "")
        hits = scan_script(label, text)
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", label)[-120:]
        (outdir / f"script-{item['index']}-{safe_name}.txt").write_text(text, encoding="utf-8")

        print(f"[{item['index']}] {label} ({len(text)} chars)")
        if not hits:
            print("    no obvious source/sink hit")
            continue
        for kind, lineno, snippet in hits:
            print(f"    {kind:11} L{lineno}: {snippet}")
        print()

    print(f"Saved script bodies under: {outdir}/")


if __name__ == "__main__":
    main()
