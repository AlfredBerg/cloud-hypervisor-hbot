---
name: file-upload
description: "Find and exploit insecure file upload: web shells, Content-Type/extension validation bypasses, .htaccess/web.config, polyglot files, race conditions, client-side XSS, and prevention. Use when testing upload functionality."
---

# File upload vulnerabilities

File upload flaws occur when the server fails to validate a file's name, type,
contents, size, or storage location. Worst case: uploaded server-side code is
executed as a web shell (RCE).

Related skills: `path-traversal`, `xxe`, `xss-finding`, `race-conditions`.

## 1. Map the upload flow

- Where is the file stored? Is it served from a web-accessible URL?
- What extensions are executed by the server (`.php`, `.jsp`, `.py`, `.shtml`,
  `.asp`, etc.)?
- What validation happens (client-side only, `Content-Type`, extension
  allowlist/blocklist, magic bytes, size, AV)?
- Does the upload use a framework temp directory, random name, or move to a
  permanent directory?
- Can you request the uploaded file, and does the server execute it or serve
  its source?

## 2. Exploit to RCE

### Unrestricted upload

Upload a web shell and request it:

```php
<?php echo system($_GET['command']); ?>
```

```text
GET /uploads/exploit.php?command=id
```

Other useful one-liners:
```php
<?php echo file_get_contents('/path/to/file'); ?>
```

### Bypass Content-Type validation

If the server trusts the multipart part's `Content-Type`, change it to an
allowed type (e.g. `image/jpeg`) while keeping the malicious extension/content.

### Bypass extension validation

- **Alternative executable extensions**: `.php5`, `.phtml`, `.phar`, `.shtml`,
  `.asa`, `.cer`, `.jspx`, etc. (server/framework dependent).
- **Case variation**: `exploit.pHp` if validation is case-sensitive but server
  is not.
- **Multiple extensions**: `exploit.php.jpg`, `exploit.jpg.php`.
- **Trailing characters**: `exploit.php.` (Windows strips trailing dot),
  trailing spaces, `%00`, semicolons.
- **URL encoding**: `exploit%2Ephp`, `%252Ephp`.
- **Non-recursive stripping**: `exploit.p.phphp` where removing `.php` leaves
  `exploit.php`.
- **Unicode normalization/multibyte** tricks that become `.` or null bytes.

### Configuration file upload

If you can upload directory-specific config files:

- Apache `.htaccess`:
  ```apache
  AddType application/x-httpd-php .l33t
  ```
  Then upload `shell.l33t` and execute it.
- IIS `web.config` with handlers/mime mappings.
- Upload to a different directory via path traversal so the file lands in an
  executable location (`../` in filename / upload path).

### Validate contents: polyglot

If the server checks magic bytes/dimensions:

- Create a polyglot file (e.g. valid JPEG + PHP using ExifTool or similar).
- Use an image/format that also supports embedded script/metadata (SVG, PDF,
  XML).
- Upload an SVG containing script for stored XSS if served inline from the same
  origin.

### Race conditions

If the server uploads the file to the final location, validates, then deletes it
on failure, race the validation:

- Upload malicious file, then immediately request it many times in parallel
  before deletion.
- For URL-based uploads, force the server to fetch a large/slow file to extend
  the temporary window, and brute-force/guess the temporary filename or
  directory.
- Cross-link `race-conditions`.

### PUT method

If the server accepts `PUT`, you may be able to write files without an upload
form:

```text
PUT /images/exploit.php HTTP/1.1
Content-Type: application/x-httpd-php
Content-Length: ...
```

Check `OPTIONS` for allowed methods.

### Non-RCE impacts

- Stored XSS via uploaded HTML/SVG served from the same origin.
- XXE via uploaded SVG/Office/XML files processed server-side.
- Information disclosure: source code served as text, directory listing,
  metadata/EXIF leaks.
- DoS via large files/disk exhaustion.

## 3. Verification

Prove code execution with a harmless command (`id`, `whoami`) or read a known
file. Use unique filenames and clean up test files. Avoid destructive payloads.

## 4. Prevention

- Allowlist file extensions and validate actual content (magic bytes + parser
  checks), not just `Content-Type`.
- Generate random filenames; do not trust user-supplied names/paths.
- Store uploads outside the web root, or in a location where scripts cannot
  execute; serve via a download handler with forced `Content-Type` +
  `Content-Disposition` and `X-Content-Type-Options: nosniff`.
- Validate size and content; scan for malware if files are shared.
- Validate before moving to permanent storage; use framework upload handlers.
- Restrict web server execution in upload directories and disable unused
  methods like PUT.
