---
name: http-request-smuggling
description: "Find and exploit HTTP request smuggling and desync: CL.TE, TE.CL, TE.TE obfuscation, H2.CL/H2.TE, response queue poisoning, request tunnelling, client-side desync, detection, and prevention. Use when front-end/back-end HTTP parsing may differ."
---

# HTTP request smuggling

Request smuggling exploits differences between front-end and back-end servers
in determining request boundaries (Content-Length vs Transfer-Encoding, HTTP/1
downgrading from HTTP/2, etc.). It can bypass controls, poison caches, capture
other users' requests, and enable reflected XSS.

Related skills: `web-cache-attacks`, `xss-header-and-cache`, `ssrf`.

Use Burp Repeater/Turbo Intruder (switch protocols manually); ensure "Update
Content-Length" is off when crafting payloads.

## 1. Classic desync types (HTTP/1)

- **CL.TE**: front-end uses `Content-Length`, back-end uses
  `Transfer-Encoding: chunked`.
  ```http
  POST / HTTP/1.1
  Host: target
  Content-Length: 13
  Transfer-Encoding: chunked

  0

  SMUGGLED
  ```
- **TE.CL**: front-end uses `Transfer-Encoding`, back-end uses `Content-Length`.
  ```http
  POST / HTTP/1.1
  Host: target
  Content-Length: 3
  Transfer-Encoding: chunked

  8
  SMUGGLED
  0

  ```
  (Include final `\r\n\r\n` after `0`; front-end strips chunked framing.)
- **TE.TE**: both support TE, but one ignores an obfuscated header. Obfuscations:
  `Transfer-Encoding: xchunked`, space before colon, duplicate TE headers,
  tab after colon, leading space before header, `X: X\nTransfer-Encoding: chunked`,
  newline in header name, etc.

## 2. Detecting smuggling

- **Timing**: send an ambiguous request; front-end response may time out while
  back-end waits for the rest of the body (or vice versa).
- **Differential responses**: send a request where the smuggled prefix affects
  the next request; use distinct paths/headers and observe status codes/bodies.
- **CL.0**: server ignores Content-Length on some endpoints (e.g. static
  resources, GET/HEAD), treating body as next request. Test by sending a
  request with a body to an endpoint that doesn't expect one.
- **HTTP/2**:
  - H2.CL: front-end uses HTTP/2 frame length, back-end uses Content-Length.
  - H2.TE: front-end strips/handles TE differently; HTTP/2 downgrading may
    introduce TE semantics.
  - CRLF injection in header values -> request splitting/tunnelling.
  - Response queue poisoning: smuggle a request that causes the back-end to
    return an extra response, desynchronising the queue.
- **Browser-powered / client-side desync**: use a normal browser-compatible
  request (e.g. POST with Content-Length, or CL.0 on a GET) to make the victim's
  browser poison its own connection. Useful when you cannot send malformed
  requests directly.
- **Pause-based desync**: server pauses request processing after headers/body
  under some conditions; combine with timing.

Use a dedicated connection and avoid poisoning production traffic/tests; use
unique paths and clear canaries.

## 3. Exploitation

- **Bypass front-end access controls**: smuggle a request to `/admin` that the
  front-end would reject.
- **Capture other users' requests**: smuggle a request and read the next
  response (e.g. victim's session, headers, private data).
- **Web cache poisoning/deception**: smuggle a response for a cached URL.
- **Reflected XSS**: poison the next response via a smuggled request carrying
  an XSS payload (cross-link `xss-header-and-cache`).
- **Request tunnelling** (HTTP/2): wrap a second request inside a request body;
  front-end/back-end treat inner request as separate; can bypass access
  controls and poison caches.

## 4. Verification

Prove the desync with controlled differentials (status, body marker, timing)
before attempting impact. Use a Collaborator/collector when exfiltrating.
Clean up poisoned caches/connections and avoid affecting other users.

## 5. Prevention

- Use HTTP/2 end to end; disable HTTP downgrading if possible.
- If downgrading, validate rewritten requests: reject newlines in header
  values, colons in header names, spaces in method, ambiguous CL/TE.
- Normalize ambiguous requests at the front-end and reject ambiguous requests at
  the back-end (close connection).
- Never assume requests have no body (fixes CL.0/client-side desync).
- Drop backend connections on server-level exceptions; disable reuse where
  possible (doesn't stop tunnelling).
- Keep front-end/back-end HTTP parsers patched and consistent.
