---
name: business-logic
description: "Find and exploit business logic/application logic flaws: trust in client-side controls, unconventional input, broken assumptions about user behavior, workflow/state-machine bypass, domain-specific pricing/discount abuse, encryption oracles, and email parser discrepancies."
---

# Business logic vulnerabilities

Logic flaws are design/implementation mistakes that let attackers elicit
unintended behavior through legitimate functionality. They are app-specific and
usually missed by automated scanners.

Related skills: `race-conditions`, `access-control`, `authentication`,
`file-upload`, `api-testing`.

## 1. Testing mindset

For each feature, ask:

- What are the business rules and expected state transitions?
- What assumptions does the developer make about user behavior, input, and order
  of operations?
- What happens if I use Burp/`bctl` to bypass client-side controls and submit
  data directly?
- What if I remove, duplicate, reorder, or change parameters/types?
- How can two features interact in an unintended way?

## 2. Common flaw classes

### Excessive trust in client-side controls

Client-side validation/price/role/quantity checks can be bypassed by editing the
request:

- Price, quantity, discount, shipping, total fields submitted by the client.
- Hidden fields/role/status flags.
- Validation only in JS; send requests directly to endpoints.
- Add/remove/modify JSON fields (mass assignment, cross-link `api-testing`).

### Failing to handle unconventional input

- Negative numbers, zero, decimals, huge/small values, overflow/underflow.
- Example: funds transfer checks `amount <= balance` but doesn't reject negative
  amounts -> transfer money from victim to attacker.
- Quantities that exceed stock or produce negative totals.
- Unexpected data types (arrays/objects/booleans/null), duplicate params,
  missing values, extremely long strings.
- Inconsistent handling of exceptional input (e.g. email length/truncation,
  parser discrepancies between validation and storage).

### Flawed assumptions about user behavior

- **Required fields removed**: remove parameters/values entirely; code may take
  an unintended path (e.g. skip validation branch, access dual-use endpoint).
- **Sequence not followed**: skip steps, replay earlier steps, access later
  endpoints directly, alter state between steps.
- **Multi-step workflow**: enforce checks only on step 1/2; skip to final step or
  repeat an action; alter cart/email after validation.
- **2FA bypass**: after password step, jump directly to authenticated pages.
- **Authentication state machine**: force unexpected state via missing params.
- **Inconsistent security controls**: controls applied at signup but not later
  (e.g. admin user created then role changed later).
- **Dual-use endpoints**: same endpoint serves different roles/functions based on
  parameter presence; manipulate to access privileged branch.

### Domain-specific logic

- **E-commerce/pricing**: add items to reach discount threshold then remove them;
  apply multiple coupons/stack discounts; negative quantities; currency/rounding
  issues; buy high-value item with low price via parameter tampering; gift card
  reuse/race.
- **Referrals/credits/points**: self-referral, repeated redemption, refund loops,
  transfer between accounts, infinite money loops.
- **Access/entitlements**: trial/subscription bypass, feature flags, role
  upgrades via purchase/upgrade flow.
- **Booking/inventory**: overbooking, time/date logic, seat/room assignment.
- **Voting/rating/captcha/limits**: bypass via parameter or sequence/race.

### Encryption oracle

User input is encrypted by the app and returned (encrypted) to the user, while
other sensitive functions accept encrypted input with the same algorithm/key.
Use the oracle to generate valid ciphertext for arbitrary plaintext; test
decryption oracles/structure (block alignment, padding) to craft malicious
encrypted values (e.g. auth tokens, role fields).

### Email parser discrepancies

Different components parse email addresses differently (validation vs storage
vs access control). Use encoding/quoting/domain tricks to register or authenticate
as a restricted email/domain (cross-link `access-control`, research: splitting
the email atom). Test Unicode/IDN, comments, quoted local parts, multiple `@`,
trailing dots, encoded characters, plus aliases, length truncation.

## 3. Methodology

- Map the full workflow and data flow; identify client-side controls and server
  trust boundaries.
- Intercept every request; replay/tamper with parameters, types, order, and
  duplicates.
- Compare expected vs actual state after each step; look for errors/debug info
  when in unusual states.
- Test both low- and high-privilege roles; combine features (e.g. discount +
  gift card + refund).
- Use race conditions where limits/one-time actions exist (cross-link
  `race-conditions`).
- Consider business impact (financial loss, account takeover, data exposure).

## 4. Verification

Use a test account and reversible actions; demonstrate the unintended outcome
with exact requests/state changes. Avoid financial loss/destructive actions on
real targets.

## 5. Prevention

- Enforce all business rules and validation server-side; never trust prices,
  roles, quantities, or totals from the client.
- Validate types, ranges, signs, lengths, and mandatory fields; handle
  exceptional input explicitly.
- Enforce workflow/state-machine order and authorization at every step; check
  invariant before committing state changes.
- Make sensitive operations atomic/transactional; avoid hidden sub-states.
- Use allowlists for fields and actions; apply consistent controls across all
  entry points.
- Normalize/parse identifiers (emails, URLs) with a single canonical parser and
  validate consistently at every layer.
- Log and monitor anomalous business actions; use rate limits.
