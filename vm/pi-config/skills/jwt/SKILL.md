---
name: jwt
description: "Test and exploit JWT/JWS tokens: unverified signatures, alg none, weak HMAC secrets, RS256->HS256 algorithm confusion, jwk/jku/kid header injection, claim tampering, and prevention. Use when JWTs are used for auth/session/access control."
---

# JWT attacks

JWTs are self-contained signed JSON tokens (header.payload.signature). Flaws
usually mean signature verification is missing/broken, or an attacker can
control which key/algorithm the server uses.

Related skills: `authentication`, `oauth`, `access-control`, `ssrf`.

## 1. Decode and inspect

Split on `.`; base64url-decode header/payload. Look for claims like `sub`,
`username`, `role`, `isAdmin`, `exp`, `aud`, `iss`. Store a copy of a valid
token for tests.

Common tooling: Burp JWT Editor extension, jwt.io, Python/Node libraries,
hashcat. Use `bctl` to replay modified tokens (e.g. in `Authorization` cookie/
header via page fetch or Burp).

## 2. Signature verification flaws

- **Unverified signature**: server calls `decode()` instead of `verify()`.
  Modify payload claims (e.g. `isAdmin: true`, `username: admin`) and keep the
  original signature or remove it. If accepted, forge tokens at will.
- **`alg: none`**: unsigned JWT accepted. Set header `{"alg":"none"}` and remove
  signature but keep trailing dot:
  `header.payload.` . Bypass filters with capitalization (`None`, `NONE`),
  whitespace, or alternate encodings.
- **Weak HMAC secret**: HS256 uses a shared secret. Crack offline with hashcat:
  ```bash
  hashcat -a 0 -m 16500 <jwt> <wordlist>
  ```
  Also try common/placeholder secrets, small brute force, or source leaks. Once
  known, re-sign any header/payload.
- **Algorithm confusion (RS256 -> HS256)**: server verifies RS256 with a public
  key but trusts the token's `alg`. Change header to `HS256` and sign the token
  using the **public key** bytes as the HMAC secret. Obtain public key from
  `/.well-known/jwks.json`, TLS cert, or derive from two JWTs (RSA sign2n
  tooling). Try variations (`HS384`, `HS512`) and key formats.
- **Claim tampering**: change `sub`, `role`, `isAdmin`, `email`, `exp`, `aud`
  once signature verification is bypassed. Check whether token claims are
  trusted over server-side state (e.g. expired tokens, revoked tokens).

## 3. Header parameter injections

- **`jwk` (embedded JWK)**: server trusts a key embedded in the token header.
  Generate your own RSA key pair, sign a modified JWT, and embed the matching
  public JWK in `jwk`; update `kid` to match if needed. If accepted, you can
  forge tokens.
- **`jku` (JWK Set URL)**: server fetches keys from a URL in the header. Host
  your own JWK Set on an attacker URL (or one allowed by filter), sign tokens
  with your key. Bypass host allowlists with URL parsing tricks (userinfo,
  DNS, open redirect) — see `ssrf`.
- **`kid` (Key ID)**: used to look up key. Try:
  - Path traversal: `"kid":"../../../../dev/null"` and sign with an empty
    secret (file content = empty string). Also point to known predictable files.
  - SQL injection if kid is used in a DB lookup.
  - Command injection/file read if kid passed to shell/file APIs.
- **`cty` / `x5c`**: after bypassing signature, try changing `cty` to
  `text/xml` or `application/x-java-serialized-object` for XXE/deserialization
  (cross-link `xxe`, `insecure-deserialization`); `x5c` self-signed cert
  injection/parsing vulnerabilities.

## 4. Verification

Prove identity/privilege change with a test account or lab target (e.g. access
admin panel, change another user's data). Keep modified tokens and responses as
evidence. Avoid touching real accounts.

## 5. Prevention

- Use a current, well-maintained JWT library; understand verify vs decode.
- Enforce the expected algorithm server-side with an allowlist; never let
  untrusted `alg` choose verification behavior; reject `none` and unexpected
  algorithms.
- Verify signature properly, including issuer/audience/expiry; use strong keys.
- Do not trust `jwk`/`jku` from the token; use a strict allowlist of trusted
  JWK Set hosts or a fixed local key set.
- Treat `kid` as untrusted: map IDs to known keys, don't use in filesystem/SQL/
  command calls.
- Use strong random secrets; rotate; allow revocation/expiry; don't put tokens
  in URLs; include `aud` and validate it.
