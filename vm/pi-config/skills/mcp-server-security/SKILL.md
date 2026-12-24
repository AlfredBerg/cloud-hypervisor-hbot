---
name: mcp-server-security
description: "Test and exploit Model Context Protocol (MCP) servers: discover endpoints, interact with JSON-RPC tools/resources/prompts, test SQLi/SSRF/path traversal/access control in tools, hidden tools, fail-open auth, session-ID auth, and OAuth dynamic client registration flaws."
---

# MCP server vulnerabilities

MCP servers are web APIs that expose tools, resources, and prompts to AI
assistants. An attacker can call them directly (no AI assistant required) with
arbitrary arguments. Treat every MCP capability as a public API endpoint.

Related skills: `web-llm-attacks`, `api-testing`, `sql-injection`, `ssrf`,
`access-control`, `oauth`.

## 1. Discover the server

Look for docs/settings describing AI assistant connections, and common paths:

```text
/mcp
/sse
/.well-known/oauth-protected-resource
```

MCP uses JSON-RPC 2.0 over HTTP (usually a single endpoint) with JSON or
server-sent event responses. Example:

```http
POST /mcp HTTP/1.1
Content-Type: application/json
Accept: application/json, text/event-stream

{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_product","arguments":{"productId":"1"}}}
```

Versions differ: older flows start with `initialize` and return
`Mcp-Session-Id`; newer stateless flows may use `server/discover`.

## 2. Enumerate capabilities

Send `initialize` if needed:

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"repeater","version":"1.0"}}}
```

Then list and inspect:

- `tools/list` — tools, descriptions, input schemas, optional args
- `resources/list`, `resources/templates/list` — readable resources and URI templates
- `prompts/list` — prompt templates/arguments
- Server name/version/instructions — may reveal hidden tools/behavior

Record which requests require auth and how missing/invalid/expired tokens are
handled. Note `Mcp-Session-Id` issuance/predictability.

## 3. Test tool and resource arguments

Developers sometimes assume AI-generated arguments are safe; you can send any
value. Test each tool argument for:

- **SQL/NoSQL injection** (e.g. productId, search filters)
- **Path traversal/file read** (file names, docs)
- **SSRF** (URL/fetch/import tools)
- **Command injection** (system/shell tools)
- **Access control/IDOR**: tools that accept `userId`, `accountId`, `email`,
  `role` may trust the argument instead of the authenticated identity.
- **SSRF/XXE via resource URIs**: resources may map URIs to files, DB queries, or
  outbound HTTP:
  - Path traversal: `file:///app/docs/../../../etc/passwd`
  - Encoded traversal variants
  - Unlisted URIs / arbitrary schemes (`http://`, `file://`)
  - Another user's resource ID/URI
- **Prompt injection**: prompt arguments inserted into templates could inject
  instructions for the AI assistant or reveal sensitive data/internal
  instructions/tool names/credentials.
- **Output handling**: tool/resource responses rendered in UI could contain XSS.

Use Burp Repeater or `bctl` to send JSON-RPC requests directly. A dedicated MCP
scanner extension can enumerate capabilities.

## 4. Protocol-specific vulnerabilities

### Hidden tools are not restricted tools

A server may omit a tool from `tools/list` for a user but still execute it if
called by name. Learn hidden tool names from server instructions, docs, or
guessing, then call `tools/call` directly. Test whether authorization is
enforced at call time, not just listing time.

### Authentication fails open

Servers may accept multiple credential types (API keys, OAuth tokens) and fall
back to a default/service identity when token validation fails. Test three
requests:

- No token
- Valid token
- Well-formed but invalid token

If missing token is rejected but invalid token is accepted (or returns more
data), auth fails open. Try malformed/expired/wrong-audience tokens.

### Session ID used for authentication

Servers may validate token only at `initialize`, then trust `Mcp-Session-Id`
alone. If session IDs are predictable (sequential/weak), guess another user's
session ID and use it in `Mcp-Session-Id` to act as them without their token.
Capture your own session ID and test neighboring/modified IDs.

### OAuth / dynamic client registration

MCP servers may be OAuth 2.1 resource servers and clients auto-register with
dynamic client registration. Look for:

- Registration accepting arbitrary redirect URIs (including attacker domains)
  instead of only loopback (`http://127.0.0.1`) URIs.
- Consent remembered by client **name** or other attacker-controlled property,
  not client ID -> register a malicious client with a trusted client's name and
  skip consent (confused deputy).
- Redirect URI not strictly checked at authorization endpoint.
- Combine to steal a victim's authorization code; PKCE does not prevent this if
  attacker chooses verifier.
- Test OAuth redirect/state/scope flaws (cross-link `oauth`).

## 5. Verification

Demonstrate unauthorized data access, action, or auth bypass with a test
account. Capture JSON-RPC request/response, session headers, and resulting
state. Avoid destructive tool calls.

## 6. Prevention

- Treat every tool/resource/prompt as a public API: validate/parameterize
  arguments, enforce authz on every call/read (not only listing).
- Derive user identity from the authenticated token, never from a tool argument
  or resource URI.
- Map resource URIs to an allowlist of files/records; never pass directly to
  filesystem/HTTP clients.
- Reject invalid tokens; never fall back to a default/service identity.
- Authenticate every request; generate secure random session IDs and bind them
  to the user; don't use sessions as authentication.
- Restrict OAuth dynamic client redirect URIs (exact match, loopback only where
  appropriate); check consent against client ID; keep SDK/framework updated.
- Log and monitor tool calls; limit tool capabilities with least privilege.
