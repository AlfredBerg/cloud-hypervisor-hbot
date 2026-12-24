---
name: local-auth-bypass
description: Reproduce a signed-in UI locally by minimally mocking client-side auth-gate responses in Chrome via CDP (document-start script / DevTools override). Use for authorized security review or UI recon. This fakes rendering only, never server-side authentication, and marks mocked data clearly.
---

# Local auth bypass (client-side UI mock)

Goal: see/understand what a signed-in UI looks like **in your own browser** by
faking the minimum API responses needed for the client to render. This is a local
rendering trick, not an authentication bypass: protected server data and actions
remain inaccessible.

Only use on targets you are authorized to test, and follow any scope restrictions
(e.g. target-only traffic, no credential guessing, no server-side mutations).

## Core rule: mock as little as possible

Climb this ladder and stop as soon as the UI renders:

1. **Try with no mocks.** Inspect what actually blocks rendering (401/403 endpoints,
   anonymous user object, missing permissions, layout fetch).
2. **Mock only the gate.** Usually: current-user endpoint returns an authenticated
   user instead of `anonymous`.
3. **Mock only the next blocker.** Typically one permissions response for the
   structure, then the protected layout/page endpoint.
4. **Reuse real responses** and patch the minimum field when practical (e.g. clone
   the real site-config JSON and change one flag) instead of replacing the response.
5. **Leave everything else real.** Do not mock analytics, banners, license, search,
   etc. unless they visibly block rendering; leaving some 401s in the console is
   fine and proves the server still enforces auth.
6. **Do not fake the whole app or edit the static JS bundle.** Prefer a tiny
   `window.fetch` override injected before document start. Add mocks one at a time.

## Workflow

1. Open the target in Chrome via `bctl` (visible unless headless is requested).
2. Inspect network/console (`bctl network`, `bctl console`) and the JS bundle
   (download from the target only) to find:
   - how login state is derived (e.g. `currentuser` → `accountType === "anonymous"`),
   - which endpoints block the view (status 401/403),
   - the minimal response shape the components actually read.
3. Write a small document-start script that overrides `window.fetch` (and XHR only
   if the app uses it):
   - return a guard so repeated injection is harmless,
   - pass non-mocked URLs through to the original `fetch`,
   - intercept only the minimal gate endpoints,
   - optionally block third-party hosts if testing is target-only.
4. Inject it with CDP before navigation (or DevTools local override), then reload:
   ```bash
   bctl cdp Page.addScriptToEvaluateOnNewDocument --params-file payload.json
   bctl open https://target.example/
   ```
5. Re-check network/console; if blocked, add exactly one more mock, reload, repeat.
6. Stop once the needed UI area is visible. Do not chase unrelated 401s.

### Minimal mock script shape

```js
(() => {
  if (window.__LOCAL_UI_MOCK__) return;
  window.__LOCAL_UI_MOCK__ = true;
  const realFetch = window.fetch.bind(window);
  const json = (data, status = 200) =>
    new Response(JSON.stringify(data), {
      status,
      headers: { 'Content-Type': 'application/json' },
    });

  window.fetch = async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    const path = url.pathname;

    // Mock only what blocks rendering; everything else hits the real server.
    if (path === '/api/current-user') return json({ id: 1, name: 'Demo User [mock]', accountType: 'member' });
    if (path === '/api/permissions/123') return json({ structureId: 123, ADMINISTER: { havePermission: false } });
    if (path === '/api/layout/123') return json({ sections: [/* minimal layout */] });

    return realFetch(input, init);
  };
})();
```

Use real values/shapes observed in the app; copy only the fields the components
read. Prefer patching the real config response over inventing one.

## Mark mocked output clearly

- Prefix every locally mocked string in rendered HTML with `[mock]` (headings,
  nav names, user display name, cards, buttons, footer, placeholders).
- Include one short visible notice stating what is real vs mocked and that server
  auth/data is not bypassed.
- **Do not** mark real target assets: theme colours/fonts, logo/site name,
  application shell labels, static JS/CSS.
- Generated/mock data is placeholder data — never present it as real content.
- Log a note to the console listing mocked endpoints vs pass-through endpoints.

## Reproduce with a bctl script

Keep target-specific files in the workspace, not in `chrome-agent`. Use generic
`bctl script` + `bctl cdp --params-file`:

`reproduce.bctl`:
```
start --isolated
cdp Page.addScriptToEvaluateOnNewDocument --params-file payload.json
open https://target.example/
```
Run:
```bash
bctl stop
bctl script /path/to/reproduce.bctl --echo
```
Script paths resolve relative to the script file's directory. Stop with
`bctl stop`.

## Verify and clean up

- Confirm the server still rejects unmocked protected endpoints with 401/403.
- Do not test server-side mutation or credential guessing.
- Check screenshots/snapshots for `[mock]` markers and correct real/mocked split.
- Call `bctl stop` when finished.

## Pitfalls

- Mocking the user but forgetting permissions/layout — UI stays on placeholder or
  error page.
- Over-mocking endpoints that were not blocking rendering (violates minimal rule).
- Patching local state when the real gate is the server response (or vice versa).
- Forgetting duplicate-injection guards; stale `DevToolsActivePort` on reused
  profiles (fixed in `bctl`).
- Leaving mocked content unmarked, or marking real theme/logo/shell assets.
