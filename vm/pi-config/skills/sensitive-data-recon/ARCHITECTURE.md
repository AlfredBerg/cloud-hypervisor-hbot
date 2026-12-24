# sensitive-data-recon architecture

Quick triage skill that turns a live page (or existing captured artifacts) into
a small, deduplicated shortlist of potential sensitive-data leads for deeper
agent inspection.

## End-to-end flow

```mermaid
flowchart LR
    A["Target URL or local directory"] --> B{"Mode"}
    B -->|"--url"| C["bctl session: open page + wait"]
    B -->|"--scan-dir"| I["Collect text files"]

    C --> D["Capture page HTML, console,\nnetwork metadata, page meta"]
    C --> E["Read Network.responseReceived\nevents + CDP getResponseBody"]
    E --> F["responses/\nAPI/XHR/JSON/HTML/JS/CSS bodies"]
    D --> G["Extract statically referenced\nsame-origin assets"]
    G --> H["assets/\nJS/CSS/JSON/map/wasm"]
    E --> G
    F --> G

    D --> I
    F --> I
    H --> I

    I --> J["Run heuristic rules:\nknown secrets, literal config values,\nenv values, config URLs,\ninternal hosts, inline config,\nsource maps, env refs, entropy"]

    J --> K["Deduplicate / group by\nrule + value"]
    K --> L["report.md\nranked leads + dig-deeper areas"]
    K --> M["findings.json\nstructured values + occurrences"]
    C --> N["raw/\nsource artifacts for context"]
```

## Rule pipeline

```mermaid
flowchart TD
    T["Text file"] --> K["Known secret formats\n(private keys, cloud/provider tokens,\ncredential URLs, connection strings)"]
    T --> A["Keyword-first key/value scan\n(apiKey, secret, token, password,\nbaseUrl, endpoint, ...)"]
    T --> E["ALL_CAPS env-style\nliteral assignments"]
    T --> U["Absolute URLs\n(private hosts / dev/stg labels)"]
    T --> V["Env references\n(process.env / import.meta.env)"]
    T --> C["Inline JSON/config\nscript blobs"]
    T --> S["sourceMappingURL\nreferences"]
    T --> H["High-entropy values\nnear key-like context"]

    K --> O["Findings store\n(rule, value, confidence, category)"]
    A --> O
    E --> O
    U --> O
    V --> L["Env-reference leads"]
    C --> D["Inline-config leads"]
    S --> M["Source-map leads"]
    H --> O

    O --> R["Ranked report.md + findings.json"]
    L --> R
    D --> R
    M --> R
```

## Confidence model

```mermaid
flowchart LR
    H["High\nknown secret formats,\ncredential-bearing URLs"] --> R["Verify in context,\nthen investigate scope"]
    M["Medium\nliteral secret-like config values,\nenv literals, strong internal hosts"] --> R
    L["Low / leads\npublic client keys, CSRF tokens,\nconfig endpoints, staging hosts,\nsource maps, entropy"] --> R
    R --> Q["Agent decides:\nprivileged credential, public identifier,\ninternal intel, or false positive"]
```

## Data and output layout

```mermaid
flowchart TB
    OUT["out/"]
    OUT --> RAW["raw/\npage.html, network.json,\nconsole.txt, page-meta.json"]
    OUT --> RESP["responses/\ncaptured network/API response bodies\n+ _fetch-log.json"]
    OUT --> ASSETS["assets/\nstatically discovered same-origin assets"]
    OUT --> REPORT["report.md\nhuman-readable ranked leads"]
    OUT --> FIND["findings.json\nstructured findings + leads"]
```

## Boundaries

- Passive + bounded: scans the loaded page, observed response bodies, and
  statically referenced assets. Does not crawl endpoints, guess credentials, or
  mutate server state.
- Heuristic by design: produces candidate areas for an agent to verify, not
  proof of a vulnerability.
- Keeps reusable code generic; target-specific wrappers and outputs stay in the
  target work directory.
