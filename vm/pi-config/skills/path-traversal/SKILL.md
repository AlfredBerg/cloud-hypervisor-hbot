---
name: path-traversal
description: "Find and exploit path traversal and directory traversal to read or write arbitrary files, including absolute paths, encoding, nested traversal, null bytes, and path-prefix bypasses. Use when a parameter feeds a filename or path."
---

# Path traversal

Path traversal (directory traversal) lets an attacker read/write files outside
the intended directory by injecting `../` or absolute paths into file APIs.

Related skills: `file-upload`, `xxe`, `information-disclosure`.

## 1. Basic test

Find parameters that reference files: `filename=`, `file=`, `path=`, `image=`,
`download=`, `template=`, `lang=`, URL path segments, multipart filenames.

Try:

```text
../../../../etc/passwd
..\..\..\windows\win.ini
```

On Unix target `/etc/passwd`; on Windows `C:\Windows\win.ini`.

## 2. Bypassing defenses

- **Absolute path**: `filename=/etc/passwd` (no traversal sequence needed).
- **Nested traversal**: `....//` or `....\/` — if the app strips `../`
  non-recursively, the inner sequence is removed leaving `../`.
- **URL encoding**: `%2e%2e%2f`, double-encoded `%252e%252e%252f`,
  `..%2f`, `%2e%2e/`, mixed encodings; backend may decode after validation.
- **Non-standard encodings**: `..%c0%af`, `..%ef%bc%8f`, overlong UTF-8,
  Unicode fullwidth slash, depending on platform/parser.
- **Path prefix validation**:
  If the app requires `filename` to start with `/var/www/images`, supply
  `/var/www/images/../../../etc/passwd`.
- **Extension validation**:
  If the app requires `.png`, try null byte termination:
  `../../../etc/passwd%00.png` (older stacks), or double encoding, trailing
  dots/spaces, or alternate data streams on Windows.
- **Backslash/forward slash normalization**, redundant separators, `.`/`..`
  segments encoded, and mixed OS separators.
- **Archive extraction**: zip-slip via `../` in archive entry names.
- **File upload path**: filename or upload directory traversal (cross-link
  `file-upload`).

## 3. File write / RCE

Reading files can reveal credentials, source code, SSH keys, config, and OS
files. If write access exists, overwrite templates, config, web-root files, cron
jobs, or upload a web shell. Consider LFI-to-RCE via log poisoning, session
files, `/proc/self/environ`, or PHP wrappers (`php://filter`, `data://`,
`expect://`) where applicable.

## 4. Verification

Use a known file (`/etc/passwd`, `win.ini`, `/proc/self/cmdline`, app config)
and compare with baseline. Avoid reading unrelated sensitive data beyond what
is needed to prove impact. Use `bctl`/Burp for requests.

## 5. Prevention

- Avoid passing user input to filesystem APIs; map IDs to server-side paths.
- Validate against a strict allowlist of filenames.
- If dynamic filenames are required, reject path separators and traversal
  sequences, then canonicalize/realpath the final path and verify it starts
  with the intended base directory (with trailing separator).
- Use a chroot/least-privilege filesystem; do not let upload directories be
  executable.
- Use indexes/lookup tables instead of filesystem paths where possible.
