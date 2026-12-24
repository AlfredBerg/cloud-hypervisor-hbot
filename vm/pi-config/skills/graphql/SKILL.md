---
name: graphql
description: "Test and exploit GraphQL APIs: endpoint discovery, universal queries, introspection/suggestions, schema analysis, argument IDOR, aliases/brute force, GraphQL CSRF, and prevention. Use when a GraphQL endpoint is present."
---

# GraphQL API vulnerabilities

GraphQL uses a single endpoint and a schema; implementation/design flaws can
expose private data, allow authorization bypass, brute-force amplification, and
CSRF.

Related skills: `api-testing`, `access-control`, `information-disclosure`.

## 1. Find the endpoint

Send a universal query:

```graphql
query{__typename}
```

Any GraphQL endpoint responds with `{"data":{"__typename":"query"}}`.

Common endpoints:

```text
/graphql
/api
/api/graphql
/graphql/api
/graphql/graphql
/v1/... (append /v1 to common paths)
```

Try different methods/content types: POST `application/json`, POST
`application/x-www-form-urlencoded`, GET with `?query=...`. Production endpoints
should only accept JSON POST; accepting GET or form enables CSRF.

## 2. Discover the schema

### Introspection

Probe:

```json
{"query":"{__schema{queryType{name}}}"}
```

Full introspection query reveals types, fields, mutations, arguments,
descriptions, input fields, enums, directives. Burp can generate introspection
queries; visualizers help map relationships.

If introspection appears disabled, try bypasses:

- Insert newline/comma/space after `__schema` so weak regexes miss it:
  ```json
  {"query":"query{__schema\n{queryType{name}}}"}
  ```
- Try GET or `x-www-form-urlencoded` in case introspection is only disabled for
  JSON POST.
- Try `__type` / field suggestions.

### Suggestions

Apollo error messages may suggest corrected field names ("Did you mean ...?").
Use tools like Clairvoyance to recover the schema from suggestions when
introspection is disabled. Note `hideSchemaDetailsFromClientErrors` in newer
Apollo.

### Explore via the app

Use the web UI to capture real queries/mutations; inspect JavaScript bundles for
hidden operations, fields, and IDs.

## 3. Test for vulnerabilities

- **Unsanitized arguments / IDOR**: add arguments for object IDs (e.g.
  `product(id: 3)` for a delisted product; `user(id: ...)`). Compare access with
  another session; GraphQL often has per-field authorization gaps.
- **Accidental private fields**: query fields not shown in UI (emails, tokens,
  internal flags) or mutations not linked in the app.
- **Field skipping / hidden data**: query mutations/fields not exposed in the
  UI; look at schema descriptions.
- **Aliases and batching**: GraphQL aliases let one request run the same
  operation many times. Bypass rate limits by brute-forcing codes/passwords in
  one HTTP request:
  ```graphql
  query {
    a: isValidDiscount(code: 1) { valid }
    b: isValidDiscount(code: 2) { valid }
    c: isValidDiscount(code: 3) { valid }
  }
  ```
  Also use aliases to enumerate IDs/fields efficiently; watch query complexity.
- **Mutation abuse**: perform unauthorized state changes if checks are missing
  or based on user-supplied IDs.
- **Introspection/schema exposure**: private fields/descriptions/tokens leaked
  in schema.
- **Injection into resolvers**: arguments may reach SQL/NoSQL/OS/file/SSRF sinks;
  test like any API (cross-link those skills).
- **GraphQL CSRF**: if endpoint accepts GET or form-encoded POST without CSRF
  tokens, craft a victim request that executes a mutation. JSON-only POST with
  content-type validation is resistant.

## 4. Verification

Use a harmless query to prove data access or state change. Show exact query,
response, and session context; avoid dumping unrelated user data.

## 5. Prevention

- Disable introspection and schema suggestions in production if not needed;
  review schema so private fields aren't exposed.
- Enforce authorization on every field/object/mutation, not just top-level
  queries.
- Validate arguments; use parameterized queries and allowlists.
- Limit query depth, aliases, field count, root fields, and query size; use cost
  analysis and rate limiting.
- Only accept JSON-encoded POST; validate `Content-Type`; use CSRF tokens where
  cookie-auth is used.
- Keep GraphQL framework/IDE plugins updated; disable playground/GraphiQL in
  production.
