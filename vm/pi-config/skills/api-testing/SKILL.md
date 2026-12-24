---
name: api-testing
description: "Test REST/JSON APIs and server-side parameter pollution: recon docs/endpoints, methods/content types, hidden params, mass assignment, API versioning, parameter pollution, and prevention. Use when testing APIs not fully used by the front-end."
---

# API testing

APIs expose resources and operations beyond the UI. Test the API surface
directly: docs, endpoints, methods, media types, hidden parameters, mass
assignment, and server-side parameter pollution.

Related skills: `graphql`, `access-control`, `authentication`, `nosql-injection`,
`web-llm-attacks`, `mcp-server-security`.

## 1. Recon

### Documentation

Look for:

```text
/api
/swagger/index.html
/openapi.json
/swagger.json
/redoc
```

Also inspect JS files, mobile apps, and browser network traffic for endpoint
paths, params, and object shapes. Investigate base paths above discovered
resources (`/api/swagger/v1/users/1` -> `/api/swagger/v1`, `/api/swagger`,
`/api`).

Machine-readable OpenAPI docs can be parsed/crawled; keep docs secure and up to
date.

### Endpoint discovery

- Look for `/api/` patterns, version prefixes (`/v1`, `/v2`), and common
  resource names.
- Use Burp Intruder/Param Miner with API wordlists based on app terminology.
- Test all HTTP methods on each endpoint: GET, POST, PUT, PATCH, DELETE, OPTIONS.
  Try method override params/headers (`_method`, `X-HTTP-Method-Override`).
- Test supported content types: JSON, XML, form-urlencoded, multipart, plain
  text. Behavior may differ (e.g. XML parser vulnerable to XXE while JSON is not).
- Check responses/errors for version, schema, and parameter hints.

## 2. Hidden parameters and mass assignment

### Hidden parameters

Compare GET responses with the object fields returned. Try adding fields from
GET/PATCH responses to update requests and observe behavior.

### Mass assignment (auto-binding)

Frameworks may bind request properties directly to internal objects. If a
`PATCH /api/users` accepts `username` and `email`, try adding fields seen in
GET responses, e.g.:

```json
{"username":"wiener","email":"wiener@example.com","isAdmin":true}
```

Test invalid values too (`"isAdmin":"foo"`); different behavior suggests the
field is bound. Then set `isAdmin:true` or `role:admin` and check privilege.

## 3. Server-side parameter pollution (SSPP)

SSPP occurs when an application forwards user input into an internal API
request's query/body/path without proper encoding, allowing parameter
injection/override.

Test in query/path parameters that the server uses to call internal APIs:

- Inject encoded delimiters:
  - `%26` -> `&` (add/override internal query parameters)
  - `%23` -> `#` (truncate internal request)
  - `%3f` -> `?`
  - `;`, `=` and newlines
- Duplicate parameters and array syntax to override internal values.
- Examples:
  - If app calls `/internal/users/{id}`, supply
    `id=1%26role=admin` or `id=1#`.
  - If app appends `?name=userInput`, try `userInput%26admin=true` or
    `userInput%23` to truncate.
  - Try parameter name pollution: `param=value&internal=...`, `param[internal]=...`.
- Path traversal in path segments forwarded to internal APIs.
- Content-type conversion: send JSON/form/XML and observe internal handling.
- Check for reflected/leaked internal errors that reveal the internal URL
  structure.

If you can control an internal parameter like `role`, `email`, `userId`, or
`url`, pivot to access control / SSRF / injection.

## 4. Other API flaws

- Broken object-level authorization / IDOR (cross-link `access-control`).
- Broken authentication on old versions (`/v1` without auth).
- Excessive data exposure in responses (private fields/tokens).
- Rate limiting: test per-user/per-endpoint; try parallel requests/aliases.
- Error responses leaking stack traces/internal endpoints.
- CORS/CSRF behavior for cookie-auth APIs (cross-link `cors`, `csrf`).

## 5. Verification

Use a test account; prove unauthorized data access/field modification with
minimal actions. Record request/response pairs and exact JSON/params.

## 6. Prevention

- Keep docs updated/secure; don't expose internal APIs or debug docs publicly.
- Allowlist HTTP methods and validate `Content-Type`.
- Enforce object/field-level authorization on every endpoint and version.
- Allowlist properties that can be bound/updated (block `isAdmin`, `role`,
  `id`, etc. via mass assignment protection).
- Properly encode user input before inserting into internal API URLs/params;
  never trust client-supplied parameter names.
- Use consistent auth on all API versions; return generic errors.
- Rate-limit/validate input; monitor anomalies.
