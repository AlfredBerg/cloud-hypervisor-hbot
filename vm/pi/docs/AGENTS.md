# LLM Wiki Schema

This directory is a persistent, LLM-maintained knowledge base following the
**LLM Wiki** pattern. Everything under `wiki/` is written and maintained by the
LLM; the human curates sources, asks questions, and directs the work.

## Layout

- `raw/` — immutable source documents (articles, papers, notes, transcripts,
  images, data files). Read from it, **never edit or delete** anything here.
- `wiki/` — LLM-owned markdown pages: source summaries, entity pages, concept
  pages, comparisons, syntheses, and answers worth keeping.
- `wiki/index.md` — content catalog. Read this first when answering a query.
  Update it on every ingest.
- `wiki/log.md` — append-only chronological record of ingests, queries, and
  lint passes. Never rewrite history; append new entries.
- `AGENTS.md` — this schema. Co-evolve it with the human when conventions change.

## Conventions

- Use kebab-case filenames (e.g. `wiki/cloud-hypervisor.md`).
- Start every wiki page with YAML frontmatter:

  ```yaml
  ---
  title: Page Title
  type: entity | concept | source | synthesis | comparison | overview
  tags: []
  created: YYYY-MM-DD
  updated: YYYY-MM-DD
  sources: []
  ---
  ```

- Link related pages with Obsidian-style wikilinks: `[[page-name]]` or
  `[[page-name|display text]]`. Every page should have meaningful inbound and
  outbound links; add links from existing pages when creating a new page.
- Cite sources using their path under `raw/` (e.g. `raw/article-title.md`) and,
  where useful, a section or quote.
- When new information contradicts an existing claim, do not silently overwrite
  it: update the page and call out the contradiction explicitly with both
  sources and dates.
- Keep pages atomic and focused. Split a page when it starts covering multiple
  unrelated entities or concepts.
- Prefer concrete, dated statements over vague summaries.

## Operations

### Ingest

When the human adds a source to `raw/` and asks to ingest it:

1. Read the source in full (and view referenced images separately if needed).
2. Discuss key takeaways with the human, then create/update:
   - a source summary page in `wiki/` (linked from the index),
   - relevant entity, concept, and topic pages across the wiki,
   - cross-references in both directions,
   - contradiction callouts where the new source conflicts with older claims.
3. Update `wiki/index.md` with the new/changed pages.
4. Append an entry to `wiki/log.md`.

A single source may touch many pages; update all affected pages in one pass.

### Query

When answering a question:

1. Read `wiki/index.md`, then open the relevant wiki pages.
2. Answer with citations to wiki pages and raw sources.
3. If the answer is a useful synthesis, comparison, table, or analysis, file it
   back into `wiki/` as a new page, link it from related pages, update
   `wiki/index.md`, and append a query entry to `wiki/log.md`.

### Lint

When asked to lint or health-check the wiki, look for:

- contradictions or stale claims superseded by newer sources,
- orphan pages with no inbound links,
- concepts mentioned repeatedly but lacking their own page,
- missing cross-references,
- data gaps worth filling with a new source or web search,
- index entries that are missing or point to renamed pages.

Fix what is safe to fix, list proposed new sources/questions, update
`wiki/index.md`, and append a lint entry to `wiki/log.md`.

## Index format

Organize `wiki/index.md` by category, with a link and one-line summary per page:

```markdown
## Concepts

- [[cloud-hypervisor]] — Lightweight KVM VMM used to run the pi and chrome VMs.
```

## Log format

Append entries with a consistent prefix so they are grep-able:

```markdown
## [YYYY-MM-DD] ingest | Source Title
## [YYYY-MM-DD] query | Question summary
## [YYYY-MM-DD] lint | Summary of pass
```
