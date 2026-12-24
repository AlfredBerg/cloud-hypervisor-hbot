---
name: oauth
description: "Test OAuth 2.0 / OpenID Connect authentication flows: implicit-flow trust, state CSRF, redirect_uri validation bypasses, code/token leakage via open redirect or proxy pages, scope upgrades, unverified registration, and prevention."
---

# OAuth authentication vulnerabilities

OAuth is widely used for third-party login. Vulnerabilities usually stem from
client-side implementation flaws or authorization-server misconfiguration.

Related skills: `authentication`, `access-control`, `jwt`, `ssrf`.

## 1. Map the flow

Proxy the login flow and identify interactions:

- Authorization endpoint request contains `client_id`, `redirect_uri`,
  `response_type` (`code`/`token`), `scope`, `state`, optional `nonce`,
  `code_challenge` (PKCE), `response_mode`.
- Callback endpoint receives `code` (authorization code flow) or token in URL
  fragment (implicit flow).
- Token exchange/API calls to `/token`, `/userinfo`, resource APIs.

Recon the authorization server:

```text
/.well-known/oauth-authorization-server
/.well-known/openid-configuration
```

These disclose endpoints, grant types, scopes, and features.

## 2. Client application flaws

### Implicit flow trust

In implicit flow, the client receives user data/token in the browser then often
POSTs it to the server to "log in". The server may trust the submitted data
without validating that the token matches the identity. Intercept the POST and
modify user fields (`username`, `email`, `sub`, `userId`) to impersonate another
user, or alter the token/identity binding.

### Flawed CSRF protection (`state`)

If the authorization request has no `state` (or weak state validation):

- **Forced OAuth profile linking**: attacker starts OAuth linking with their own
  social account, stops before callback, sends the callback URL to the victim;
  victim's account gets linked to attacker's social account -> account takeover.
- **Login CSRF**: trick victim into logging in to attacker's account.
- Test whether state is required, validated, and tied to the user's session.

### Redirect URI leakage

If `redirect_uri` validation is weak, steal authorization codes/tokens:

- **Redirect URI manipulation**:
  - Path/query/fragment additions within allowed prefix
  - `https://default-host.com &@foo.evil-user.net#@bar.evil-user.net/`
  - Duplicate `redirect_uri` parameters (server-side parameter pollution)
  - `localhost`/`127.0.0.1` allowance: `localhost.evil-user.net`
  - Change `response_mode` (query/fragment/web_message) to alter parsing
  - Directory traversal within allowed domain:
    `https://client-app.com/oauth/callback/../../example/path`
- **Proxy page**: point redirect_uri to a whitelisted page that leaks query/
  fragment to attacker via open redirect, XSS, HTML injection, or insecure
  web messaging. For implicit flow, find a page that reads the fragment and
  forwards/leaks it.
- **HTML injection + Referer**: point redirect_uri to a page with injected
  `<img src="evil">`; full URL (including code) may leak in Referer.
- **Code exchange**: attacker sends victim's stolen code to the legitimate
  callback endpoint to complete login. Note `state`/nonce doesn't prevent
  redirect_uri attacks because attacker can generate their own state.

## 3. Authorization server flaws

- **Leaking codes/tokens** via redirect_uri/origin validation mistakes.
- **Flawed scope validation**:
  - Authorization code flow: after obtaining token for `openid email`, add
    extra scopes (`profile`, etc.) in token exchange if server doesn't validate
    scope against original consent.
  - Implicit flow: add extra `scope` to `/userinfo` requests if server trusts
    it.
- **Unverified user registration**: register an account with the victim's
  email/identity on the provider; client may trust unverified email and log in
  as victim.
- **OpenID Connect**: test `nonce`/ID token validation, `email_verified`,
  redirect URI, audience/issuer checks, discovery document trust.
- **PKCE**: verify `code_challenge`/`verifier` validation; PKCE prevents code
  interception but not flows where attacker starts the flow and chooses verifier.

## 4. Verification

Use test social accounts and a test client account. Prove account linking or
access to victim data with minimal actions. Keep exact callback URLs, auth
requests, and token exchanges as evidence.

## 5. Prevention

- Prefer authorization code flow with PKCE; avoid implicit flow for classic apps.
- Use strong, unguessable `state` bound to the user's session and validate it;
  use `nonce` for OIDC.
- Strictly validate `redirect_uri` by exact match against a pre-registered
  allowlist; avoid wildcards/prefix matching; verify at authorization and token
  endpoints.
- Validate token/identity binding server-side; never trust user data POSTed by
  the browser in implicit flow.
- Validate scopes against the original consent; enforce scope down/up rules.
- Require verified emails/identity at the provider; validate ID token signature,
  issuer, audience, expiry, nonce.
- Keep OAuth client/authorization-server libraries updated; protect client
  secrets and don't put tokens in URLs.
