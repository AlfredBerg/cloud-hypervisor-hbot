---
name: access-control
description: "Find and exploit broken access control: IDOR, horizontal/vertical privilege escalation, role/parameter tampering, URL/method/header/path bypasses, multi-step and Referer-based checks. Use when testing authorization."
---

# Access control vulnerabilities

Access control determines what an authenticated user may do. Broken access
control includes vertical (lower->higher privilege), horizontal (same privilege,
other user's resources), and context-dependent (wrong workflow state) flaws.

Related skills: `authentication`, `api-testing`, `graphql`, `mcp-server-security`,
`information-disclosure`.

## 1. Map the roles and resources

With at least two accounts (e.g. user and admin, or user A and user B):

- Record all endpoints, actions, object IDs, and UI-only restrictions.
- Note hidden fields, cookies, query params, headers, and JSON properties that
  appear to encode role/permission/ownership (`role=`, `isAdmin=`, `userId=`).
- Look for admin links/URLs disclosed in JS, robots.txt, sitemaps, HTML
  comments, API responses, or error messages.

## 2. Vertical privilege escalation

- **Unprotected functionality**: browse directly to `/admin`, `/admin/deleteUser`,
  unpredictable admin URLs leaked in client JS.
- **Parameter/role tampering**: change `role=1`, `admin=true`, hidden field,
  cookie, or profile field; re-login or refresh to apply.
- **Platform misconfiguration**:
  - URL override headers: `X-Original-URL: /admin`, `X-Rewrite-URL: /admin`
    (some frameworks route based on them; front-end checks the visible path).
  - Method bypass: if `POST /admin/deleteUser` is restricted, try
    `GET /admin/deleteUser` if the backend accepts it.
  - Path matching discrepancies: capitalization (`/ADMIN/...`), trailing slash,
    suffix pattern matching (`/admin/deleteUser.anything` in older Spring),
    encoded characters, path parameters.
- **Role assignment via API**: mass assignment of `isAdmin`/`role` (cross-link
  `api-testing`).
- **Multi-step workflows**: perform step 1/2 as admin but skip to step 3
  directly; access controls may only be enforced on earlier steps.
- **Referer-based access control**: spoof `Referer: https://target/admin` if
  checks trust it.

## 3. Horizontal privilege escalation / IDOR

Find direct object references in parameters, paths, JSON, GraphQL, cookies:

```text
/myaccount?id=123
/api/orders/123
/download?fileId=...
```

Test changing IDs to another user's object. Try:

- Sequential IDs and predictable GUIDs; find GUIDs leaked in messages,
  reviews, shared links, API responses.
- Hidden JSON properties returned on GET (add them to PATCH/PUT requests).
- PUT/PATCH/DELETE on another user's resource; not just GET.
- Encoded/mixed-case/array/duplicate parameters (`id=123&id=456`,
  `id[]=456`).
- Redirects that still leak data in the response body.
- Admin user's profile via IDOR -> password disclosure or privileged page ->
  horizontal to vertical escalation.
- GraphQL arguments that fetch arbitrary IDs (cross-link `graphql`).
- MCP tool arguments that accept target user IDs (cross-link
  `mcp-server-security`).

## 4. Testing methodology

- Compare responses with a low-privilege user and an admin.
- Use Burp/`bctl` to capture and replay requests with modified IDs/roles/methods.
- Test direct URL access after removing UI links, and forced browsing to later
  workflow steps.
- Check both authenticated and unauthenticated access; missing auth checks are
  common on API endpoints and internal/admin routes.
- Try access from a different session to detect server-side caching/session
  bleed.

## 5. Verification

Demonstrate unauthorized access with the minimum necessary data, e.g. view or
change another test user's data or reach an admin function. Keep proof clear and
avoid altering production data.

## 6. Prevention

- Deny by default; centralize authorization checks server-side.
- Enforce ownership checks on every object access (not just UI hiding).
- Use unpredictable object references sparingly (not a substitute for authz).
- Use allowlists for fields/users can update; never bind role/admin fields from
  user input.
- Enforce consistent URL/method routing and reject unknown override headers.
- Re-check authorization on each step of multi-step workflows and on every HTTP
  method.
- Test both horizontal and vertical access in CI/security tests.
