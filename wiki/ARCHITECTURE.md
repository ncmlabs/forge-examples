# FORGE Wiki Architecture

The wiki is a documentation site whose server and agent logic are written in
FORGE. The server returns typed JSON records and a static browser app renders
them, so the FORGE code stays focused on tasks, confidence, events, pools,
flows, and supervision rather than HTML string templates.

---

## System diagram

```
                          ┌──────────────────────────────────────┐
                          │         warden wiki_supervisor       │
                          │ crash · stuck · hallucination ·      │
                          │ timeout · contradiction · budget     │
                          └────────────┬─────────────────────────┘
                                       │ manages
              ┌────────────────────────┼────────────────────────┐
              │                        │                        │
     ┌────────▼────────┐     ┌────────▼────────┐     ┌────────▼────────┐
     │ content_manager  │     │  search_agent   │     │    qa_agent     │
     │  PageLifecycle   │────▶│  subscribe ×3   │────▶│  answer_question│
     │  CRUD + states   │emit │  search + ask   │     │  + tracking     │
     └────────┬─────────┘     └────────┬────────┘     └────────┬────────┘
              │                        │                        │
              │ data.store/get/list    │ search_docs            │ answer_question
              ▼                        ▼                        ▼
     ┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
     │   ReDB (pages)  │     │   LLM (reason)  │     │   LLM (reason)  │
     └────────┬────────┘     └─────────────────┘     └─────────────────┘
              │
              │ typed JSON records
              ▼
     6 endpoints: page · pages · search · ask · generate · fact_check
              │
              ▼
     static/ front end (hash router, Markdown renderer, DOM text nodes)

     ──────────── event bus: PageCreated · PageUpdated · PagePublished ────────────
```

---

## Component inventory

| Component | Primitive | Purpose |
|-----------|-----------|---------|
| `title_of`, `cited_sources`, `generation_outcome` | `pure` | Deterministic title lookup, cited-source filtering, and generated-doc outcome assembly — no LLM calls allowed |
| `seed_page`, `get_page`, `list_pages`, `list_page_slugs`, `gather_docs`, `confidence_of` | `task` | Page storage, retrieval, listing, document gathering, and confidence-tier mapping |
| `search_docs` | `task` | LLM search with `classify` + `reason` + `when` confidence gating |
| `finalize_answer`, `answer_question` | `task` | LLM Q&A and confidence-tiered `Answer` records |
| `content_manager` | `agent` | Stateful page CRUD with lifecycle, persistent memory, event emission |
| `search_agent` | `agent` | Reactive search index — subscribes to content events |
| `qa_agent` | `agent` | Q&A wrapper with question tracking |
| `generate_docs` | `flow` | 5-wave DAG: scan → extract (parallel ×3) → generate → fact-check → publish |
| `extract_claims`, `fact_checker`, `fact_check_fallback`, `classify_verdict`, `verify_document` | `task` | Claim extraction, per-claim checking, verdict classification, report assembly |
| `fact_check_panel` | `pool` | 3 workers, majority strategy, 30s timeout, fallback |
| `fact_check_detail` | `pool` | 3 workers, all strategy (collects every verdict) |
| `wiki_supervisor` | `warden` | Supervises all 3 agents with failure policies and a retry budget |
| `forge_wiki` | `system` | Wires agents: `content >> search >> qa` |
| `PageLifecycle` | `states` | State machine: draft → review → published → archived |
| `PageCreated`, `PageUpdated`, `PagePublished` | `event` | Typed cross-agent notifications |
| `page`, `pages`, `search`, `ask`, `generate`, `fact_check` | `endpoint` | HTTP routes returning typed records as JSON |
| `requires ... on fail: give ...` | `requires` | Guard clauses on state transitions and CRUD input |
| `when result.sure / .unsure / else` | `when` | Confidence-aware branching |
| `#! boundary: server` / `shared` | `boundary` | Server/shared compilation boundary |
| `fn main` (`test/logic_test.forge`) | `fn` | Standalone mock-run entry point for task coverage |

Static types (`Page`, `PageSummary`, `PageList`, `SearchResponse`, `Answer`,
`GeneratedDocs`, `FactCheck`) and the events/state machine live in
`shared.forge` under `#! boundary: shared`. `server.forge` is the server
boundary and imports `llm.reason`, `llm.classify`, `data.store`, `data.get`,
`data.list`, and `text.replace`.

---

## Data flow

A page request follows this path:

```
Browser                  FORGE Runtime                    ReDB
  │                          │                             │
  │ #/page/agent             │                             │
  │ GET /page?slug=agent     │                             │
  │─────────────────────────▶│                             │
  │                          │ data.get("page:agent")      │
  │                          │────────────────────────────▶│
  │                          │◀────────────────────────────│
  │                          │ title_of(slug, content)     │
  │◀─────────────────────────│ Page {slug,title,content,   │
  │  JSON (200)              │       status:"ok"}           │
  │                          │                             │
  │ app.js Markdown renderer → DOM text nodes               │
```

Empty slugs return `400` (`missing_slug`); unknown slugs return `404`
(`not_found`) with the same `Page` shape.

LLM-powered requests add a confidence-gated reasoning step:

```
GET /ask?question=...
  → answer_question(question)
  → gather_docs() → data.list("page:") → data.get each page
  → sources = list_page_slugs()
  → draft = reason "..." with docs context
  → finalize_answer(question, draft, sources)
      sources = cited_sources(draft, sources)
      when draft.sure   → {confidence:"sure",   status:"ok",      sources}
      when draft.unsure → {confidence:"unsure", status:"ok",      sources}
      else              → {confidence:"unknown",status:"unknown", sources:[]}
  → JSON Answer
```

`search_docs` follows the same tiering: empty queries return `400`
(`empty_query`); `sure` and `unsure` return `status:"ok"`; the fallback returns
`status:"no_results"` with a fixed message. `finalize_answer` branches on the
`uncertain<Text>` metadata directly rather than matching words in the answer,
and `cited_sources` keeps only slugs whose `/docs?slug=<slug>)` link appears in
the answer, so `sources` names only pages the answer actually links to.

---

## Event flow

Content changes propagate through typed events to reactive subscribers:

```
content_manager                    event bus                  search_agent
  │                                   │                           │
  │  emit PageCreated(slug, title)    │                           │
  │──────────────────────────────────▶│                           │
  │                                   │  on PageCreated           │
  │                                   │──────────────────────────▶│
  │                                   │     index_version += 1    │
  │                                   │                           │
  │  emit PageUpdated(slug)           │                           │
  │──────────────────────────────────▶│                           │
  │                                   │  on PageUpdated           │
  │                                   │──────────────────────────▶│
  │                                   │     index_version += 1    │
  │                                   │                           │
  │  emit PagePublished(slug)         │──────────────────────────▶│
  │                                   │     published page noted  │
```

Events are defined in `shared.forge` so server code (and a future client
boundary) can reference them. `generate_docs` publishes `PageUpdated` for
`auto-reference` when generated docs are stored.

---

## Supervision tree

The `wiki_supervisor` warden manages `search_agent`, `content_manager`, and
`qa_agent` with escalating recovery policies:

| Failure | First response | Escalation |
|---------|----------------|------------|
| `hallucination` | `restart, self` | After 3: `escalate` |
| `stuck` | `nudge, self` | After 5: `restart` |
| `crash` | `restart, self` | After 3: `escalate` |
| `timeout` | `restart, self` | — |
| `contradiction` | `escalate, self` | — |
| `budget` | `downgrade, self` | After 2: `escalate` |

Global rate limit: `max_retries 10 per 1h then escalate`.

The `self` directive means the agent attempts self-recovery before the warden
intervenes. On escalation, the agent is removed from the supervision tree — the
wiki continues serving with degraded functionality. In the wiki server only
`search_agent` declares event subscriptions, so agents without handlers exit
after startup in a standalone `forge serve` run.

---

## Confidence pipeline

Confidence flows from the LLM to the typed record and then to the browser:

```
LLM (reason/classify)          FORGE task                JSON + static UI
  │                               │                          │
  │ uncertain<Text>               │                          │
  │──────────────────────────────▶│ when .sure → "sure"      │
  │                               │ when .unsure → "unsure"  │
  │                               │ else → "unknown"         │
  │                               │                          │
  │                               │ SearchResponse/Answer    │
  │                               │ status: ok/no_results/   │
  │                               │ unknown                  │
  │                               │─────────────────────────▶│
  │                               │                          │ badge badge-sure
  │                               │                          │ badge badge-unsure
  │                               │                          │ (unknown default)
```

The JSON records expose only the confidence tier (`sure`, `unsure`, `unknown`);
the typed FORGE source has no numeric confidence accessor. The browser app maps
the tier to a badge and tooltip; it does not guess confidence from answer text.
Model answers carry a measured confidence from the provider or unknown when it
returns none; an off-list `classify` label has confidence 0.0, and unreliable or
unknown confidence takes the `else` branch.

---

## Doc generation flow

`GET /generate` triggers the `generate_docs` flow, a 5-wave DAG with parallel
extraction:

```
Wave 0:  scan_files
              │
    ┌─────────┼──────────┐
    ▼         ▼          ▼
Wave 1:  extract_    extract_    extract_
         tasks       agents      flows        ← parallel
    │         │          │
    └─────────┼──────────┘
              ▼
Wave 2:  generate_reference  → store page:auto-reference only if confidence
                              is sure or unsure
              │
              ▼
Wave 3:  fact_check          → verify_document(reference) → store
                              page:fact-check-report only if confidence is
                              sure or unsure
              │
              ▼
Wave 4:  publish          ← emit PageUpdated if auto-reference was stored;
                            return GeneratedDocs
```

Each extraction stage uses `reason` with anti-hallucination guardrails ("Use
ONLY what appears in the documentation. Do not invent syntax."). The
`generate_reference` stage combines all extractions into a Markdown document,
and `fact_check` verifies it through both pools before publishing; each
fact-checker prompt checks the claim against the supplied document text. The
endpoint returns a `GeneratedDocs` record listing only the pages actually
stored, with the aggregate confidence (`sure`, `unsure`, or `unknown`) and
`status: "ok"` or `status: "not_stored"` when nothing was stored.

---

## Fact-check pools

Two pools with different strategies verify documentation:

**`fact_check_panel`** — majority vote (2 of 3 must agree):
- 3 `fact_checker` workers run in parallel
- Each gets the same claim plus the document text and returns YES/NO with explanation
- `strategy: majority` — the consensus answer wins
- 30s timeout with `fact_check_fallback` on expiry

**`fact_check_detail`** — all verdicts collected:
- Same 3 workers, but `strategy: all` preserves every verdict
- Used to show individual worker reasoning in the report

`verify_document` orchestrates both pools per claim, classifies verdicts
(PASS / NEEDS_REVIEW / FAIL), and builds a Markdown summary table with
per-claim details. `GET /fact_check?slug=<slug>` runs it on any stored page.

---

## Feature map

The following table maps each primitive to its concrete use in the wiki:

| # | Primitive | Where | Why |
|---|-----------|-------|-----|
| 1 | `task` | `server.forge`: content, search, QA, fact-check tasks | Data ops, LLM search/QA, claim verification |
| 2 | `pure` | `title_of`, `cited_sources`, `generation_outcome` | Deterministic title, source, and outcome logic — determinism boundary enforced |
| 3 | `flow` | `generate_docs` | Multi-stage doc generation with parallel extraction |
| 4 | `agent` | `content_manager`, `search_agent`, `qa_agent` | Stateful content, search index, and QA agents |
| 5 | `pool` | `fact_check_panel`, `fact_check_detail` | Parallel fact-checking with majority/all strategies |
| 6 | `system` | `forge_wiki` | Wires agents with `>>` composition |
| 7 | `warden` | `wiki_supervisor` | Supervises agents with failure policies and retry budget |
| 8 | `event` | `shared.forge` | PageCreated, PageUpdated, PagePublished |
| 9 | `states` | `shared.forge` | PageLifecycle state machine |
| 10 | `when` | Search, QA, flow, and fact-check tasks | Confidence-aware branching throughout |
| 11 | `boundary` | `server.forge`, `shared.forge`, `client.forge`, test | Server/shared/client compilation boundaries |
| 12 | `requires` | `content_manager` CRUD and lifecycle handlers | Guard clauses on inputs and transitions |
| 13 | `endpoint` | `server.forge`: six JSON routes | HTTP routes returning typed records |
| 14 | `fn` | `test/logic_test.forge`: `fn main` | Mock-run entry point for logic coverage |

Additional builtins used: `use` (imports), `say` (logging), `emit` (events),
`subscribe` (reactive handlers), `transition to` (state changes), `memory
persistent` (ACID storage), `classify` (LLM classification), `reason` (LLM
reasoning), `data.store`/`data.get`/`data.list` (persistence), and
`text.replace` (slug derivation). Server-side `markdown.render`, `Html`,
`{!expr}` interpolation, and `[server.static]` were removed in v0.3 (#485) and
are intentionally not used.
