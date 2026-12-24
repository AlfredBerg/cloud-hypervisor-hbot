---
name: sql-injection
description: "Find and exploit SQL injection in query parameters, paths, JSON/XML bodies, cookies, headers, and second-order flows. Covers detection, UNION, blind boolean/time/OAST, DB fingerprinting, filter bypass, and prevention. Use when testing an app or lab for SQLi."
---

# SQL injection

SQL injection occurs when user input changes the structure of a SQL query.
Test every entry point and every query location (WHERE, UPDATE/INSERT values,
ORDER BY, table/column names, JSON/XML fields, headers/cookies, stored data).

Related skills: `nosql-injection`, `api-testing`, `information-disclosure`,
`web-llm-attacks`.

Use Burp Repeater or `bctl --session steel eval 'fetch(...)'` for HTTP testing;
do not use `curl`/`wget`.

## 1. Detect

For each input, compare baseline vs. modified responses:

- Single quote `'` (and `"` for some DBs) — look for SQL errors or behavior
  changes, not just visible error text.
- Boolean pairs: `' AND '1'='1` / `' AND '1'='2`, `OR 1=1` / `OR 1=2`
- Arithmetic/string concatenation probes
- Time-based: DB-specific `SLEEP`/`WAITFOR`/`pg_sleep`
- Out-of-band (OAST): trigger DNS/HTTP via DB-specific functions
- Look for systematic differences in status, body, length, timing, cookies, or
  headers.

Context matters: input may be inside quotes, numeric, JSON, XML, `LIKE`, or an
`ORDER BY`. Try closing the context and commenting out the rest (`--`, `#`,
`/* */`; note MySQL `-- ` needs a space).

SQL injection can also occur in:

- `ORDER BY` (sort column/direction)
- Table/column identifiers (often need DB-specific syntax or stacked queries)
- `INSERT`/`UPDATE` values and WHERE clauses
- JSON/XML parameters parsed then used in SQL
- Second-order/stored flows: input is stored safely, then later concatenated
  into a query (e.g. profile/username used in an admin report or password reset)

## 2. Exploit

### Retrieval and logic bypass

- Retrieve hidden data: `category=Gifts'--`
- Auth bypass: username `administrator'--`, blank password
- Always-true conditions can affect multiple queries; be careful with UPDATE or
  DELETE statements.

### UNION attacks

1. Find number of columns: `' ORDER BY 1--`, `' ORDER BY 2--`, ... or
   `' UNION SELECT NULL--`, `' UNION SELECT NULL,NULL--`
2. Find text-compatible columns: replace NULLs with `'a'`.
3. Retrieve data:
   ```sql
   ' UNION SELECT username,password FROM users--
   ```
4. Get DB metadata:
   - MySQL/PostgreSQL/MSSQL: `information_schema.tables`,
     `information_schema.columns`
   - Oracle: `all_tables`, `all_tab_columns`, `v$version`
   - SQLite: `sqlite_master`
5. Concatenate multiple values into one column when needed
   (`concat()`/`||`/`+`, DB-specific).

### Blind SQL injection

- Boolean-based: infer true/false per character from response differences.
- Error-based: cause conditional errors (e.g. divide by zero) if errors are
  reflected differently.
- Time-based: conditional delay per character.
- OAST: exfiltrate via DNS/HTTP (e.g. data in subdomain); works when responses
  are fully blind.

### DB fingerprinting

Use version queries (`@@version`, `version()`, `v$version`), comment syntax,
string concatenation, and error messages. Observe which payload syntax is valid.

### Filter/WAF bypass

- Encode payloads for the surrounding format: JSON Unicode escapes, XML numeric
  entities (`&#x53;ELECT`), URL/double URL encoding, Unicode normalization.
- Try comment injection inside keywords, case variation, alternate whitespace
  (`/**/`, tabs, newlines), alternate operators (`||` vs `OR`, `&&` vs `AND`),
  and DB-specific functions.
- Test different content types (form, JSON, XML) and parameter locations.
- Avoid destructive payloads; do not run `OR 1=1` where it may reach
  UPDATE/DELETE.

## 3. Verification

Prove extraction with a small, controlled query (e.g. current user/version)
before dumping large datasets. Use `bctl` to inspect responses and timing.
For OAST, use a Collaborator-style collector and poll it.

## 4. Prevention

- Use parameterized queries/prepared statements for all data values; the query
  string must be a hard-coded constant.
- Cannot parameterize identifiers (table/column/ORDER BY): allowlist exact
  permitted values.
- Use least-privilege DB accounts; avoid stacked queries in app APIs.
- Validate input types/lengths and return generic errors.
- Do not rely on WAFs or input escaping alone.
