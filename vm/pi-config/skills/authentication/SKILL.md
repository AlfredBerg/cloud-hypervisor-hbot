---
name: authentication
description: "Find and exploit authentication flaws: username enumeration, brute-force/rate-limit bypass, 2FA bypasses, password reset poisoning/broken logic, remember-me cookies, session issues, and prevention. Use when testing login and account recovery."
---

# Authentication vulnerabilities

Authentication verifies identity. Flaws are critical because they can lead to
full account takeover.

Related skills: `access-control`, `csrf`, `jwt`, `oauth`, `information-disclosure`.

## 1. Password-based login

### Username enumeration

Submit a known/guessed username with wrong passwords and compare:

- Status codes, error message text (even subtle punctuation/whitespace)
- Response body length / redirects
- Response time (try a long password to amplify timing differences)
- Account lockout behavior after several attempts
- Registration "username taken" responses

Collect candidate usernames from public profiles, emails in responses,
JavaScript, API data, and common patterns (`admin`, `first.last@company`).

### Brute force and protection bypass

- Try common password patterns and small lists first; respect scope/rate.
- If IP block resets after a successful login, interleave valid logins for
  your own account to reset counter.
- If account lockout is per-username, try a few passwords across many usernames
  (password spraying) without exceeding lockout threshold.
- Try multiple credentials in one request (arrays, JSON, parameter pollution)
  where the app accepts them.
- Bypass rate limiting via spoofable headers (`X-Forwarded-For`), different
  sessions, parameter tweaks, or alternate endpoints.
- Check HTTP Basic auth for weak/default credentials and lack of rate limiting.

## 2. Multi-factor authentication (2FA)

- **Simple bypass**: after password step, skip directly to authenticated pages;
  some apps set a logged-in session before verifying 2FA.
- **Broken logic**:
  - Forge/change the account identifier cookie/parameter between step 1 and 2
    (e.g. `account=victim`).
  - Use your own credentials to reach the 2FA page, then change the user
    parameter/cookie to the victim; brute-force the code if needed.
  - Test if 2FA code is verified against a different user/session.
- **Brute force 2FA**: 4-6 digit codes may be brute-forced if no rate limit;
  automate the full login flow and test concurrent requests.
- **Response manipulation**: compare OTP valid/invalid responses; test
  status codes and redirects.
- **Backup codes / remember-device** flows may bypass 2FA.

## 3. Other authentication mechanisms

### Remember-me / stay-logged-in cookies

- Inspect cookie format (Base64, hash, username+timestamp). Try guessing the
  construction from your own cookie, change username, replay/brute force.
- If cookie stores `base64(username:passwordhash)`, crack offline from known
  wordlists.
- Check if cookie is HTTPOnly/Secure and can be forged.

### Password reset

- **Broken reset logic**: reset form accepts token parameter but doesn't verify
  it server-side; can change username/hidden field to reset another user's
  password.
- **Password reset poisoning**: reset URL uses Host header / `X-Forwarded-Host` /
  middleware to generate the domain; inject attacker domain to capture victim's
  reset token (cross-link `host-header-attacks`).
- **Guessable tokens**: short/numeric/predictable reset tokens; try other
  users' tokens or token reuse.
- **Reset token not invalidated** after use or password change.
- **Email parser discrepancies**: may bypass domain restrictions (cross-link
  `business-logic`).

### Changing passwords

- If the change-password form has a hidden username field, tamper to target
  other users; observe username enumeration and brute-force potential.
- Test whether current-password check can be bypassed (missing/duplicate
  params).

### Session / logout

- Session fixation: does login regenerate session ID?
- Are sessions invalidated on logout/password change?
- Are session tokens predictable or leaked in URLs/logs?

## 4. Verification

Use test accounts; prove access to another account or bypassed authentication
with minimal actions. Record the exact request sequence and result.

## 5. Prevention

- Use strong password hashing (Argon2/bcrypt/scrypt) and generic login errors.
- Rate-limit and lock out intelligently; prevent username enumeration across all
  flows, including registration/reset.
- Implement 2FA verification server-side, tied to the same session/user, with
  rate limiting and replay protection; never expose an authenticated session
  before MFA completes.
- Use secure random, single-use, expiring tokens for reset/remember-me; bind
  reset tokens to the user and verify on submission; do not generate URLs from
  untrusted Host headers.
- Regenerate sessions on auth changes; set Secure/HttpOnly/SameSite cookies.
- Require re-authentication for sensitive changes (email/password/2FA).
