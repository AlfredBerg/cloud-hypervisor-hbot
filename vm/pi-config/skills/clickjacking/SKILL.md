---
name: clickjacking
description: "Find and exploit clickjacking/UI redressing: iframe overlays, prefilled forms, frame-buster bypass with sandbox, multistep overlays, DOM XSS chaining, and prevention with X-Frame-Options/CSP frame-ancestors."
---

# Clickjacking (UI redressing)

Clickjacking tricks a user into clicking a hidden/transparent page (usually in
an iframe) while believing they are interacting with a decoy page. Unlike CSRF,
it requires a user click, but CSRF tokens do not prevent it because the action
occurs on the real origin.

Related skills: `csrf`, `xss-finding`, `csp-bypass`.

## 1. Test frameability

Check response headers:

- `X-Frame-Options: DENY` / `SAMEORIGIN`
- `Content-Security-Policy: frame-ancestors 'none'` / `'self'` / allowlist
- If neither is present, the page can likely be framed by an attacker page.

Check all relevant pages, not just the homepage (some sensitive pages may omit
headers or have different policies).

## 2. Basic overlay PoC

```html
<head>
<style>
  #target_website {
    position:relative;
    width:128px;
    height:128px;
    opacity:0.00001;
    z-index:2;
  }
  #decoy_website {
    position:absolute;
    width:300px;
    height:400px;
    z-index:1;
  }
</style>
</head>
<body>
  <div id="decoy_website">Click to win a prize!</div>
  <iframe id="target_website" src="https://target.example/action"></iframe>
</body>
```

Adjust width/height/position to align the target button with the decoy click
target. `opacity` near 0 makes the iframe invisible; some browsers detect
transparent frames, so tune opacity/position.

Burp's Clickbandit automates generating the overlay: browse the target page in
the browser, perform the desired action, and it produces an HTML PoC.

## 3. Variations

- **Prefilled form input**: if the target accepts GET parameters to prefill
  form fields, append them to the iframe URL and overlay the submit button.
- **Frame busting scripts**: if the page uses JS to break out of frames, try
  `<iframe sandbox="allow-forms">` or `sandbox="allow-scripts allow-forms"`
  (without `allow-top-navigation`); the frame buster cannot detect/escape the
  top window while the page still renders and forms still work.
- **Multistep clickjacking**: overlay multiple actions/steps (e.g. add to cart,
  then buy) using multiple iframes/buttons and precise alignment; the victim
  clicks through a sequence.
- **DOM XSS chaining**: if the target has a DOM XSS triggered by a click or URL,
  frame a URL that arms the XSS and clickjack the trigger.
- **Drag-and-drop / cursor / clipboard** tricks: UI redressing extends beyond
  simple clicks; consider drag/drop, file upload dialogs, keyboard focus, etc.
- **Mobile/touch** and browser zoom variations may alter coordinates.

## 4. Verification

In a browser with a logged-in victim session, load the PoC and verify the
click triggers the intended action. Use a test account and reversible action.
Check whether the page actually framed (console/CSP errors if blocked).

## 5. Prevention

- Preferred: CSP `frame-ancestors 'none'` (or `'self'` / explicit allowlist).
- Add `X-Frame-Options: DENY` or `SAMEORIGIN` as defense-in-depth for older
  browsers (implement consistently).
- Frame-busting JS is not reliable; use headers.
- Use `SameSite` cookies and CSRF tokens, but note they don't stop clickjacking
  by themselves.
- For sensitive actions, require user confirmation/gesture and re-auth.
- Apply headers on every page/endpoint that carries sensitive UI.
