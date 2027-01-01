# FORGE Wiki

A documentation wiki built entirely in FORGE, showcasing the language's
primitives in a working application. The FORGE server exposes a typed JSON API;
a dependency-free static front end browses pages, searches with
confidence-gated LLM calls, asks questions, and displays generated reference
docs and fact-check reports.

## Prerequisites

- **FORGE** from the current v0.3 development line (see the repository README
  for the pinned commit)
- **Python 3** (only for `python3 -m http.server` to serve the static front end)
- **Anthropic API key** (optional — only for real provider answers)

The default configuration uses the `mock` LLM provider, so the app runs with no
API keys and no network calls.

## Quick start

From the repository root:

```bash
# Terminal 1 — FORGE JSON API (default http://127.0.0.1:3000)
FORGE_MOCK=1 forge serve wiki/server.forge -s wiki/shared.forge

# Terminal 2 — static front end (serve from the repository root so the shared
# Markdown renderer at shared/markdown.js is reachable)
python3 -m http.server 8000 --directory .
# open http://127.0.0.1:8000/wiki/static/

# Open in browser
open 'http://127.0.0.1:8000/wiki/static/?server=http://127.0.0.1:3000'
```

`forge serve` automatically finds [`forge.config.toml`](forge.config.toml) next
to `wiki/server.forge` and seeds every Markdown page under `wiki/content/` into
storage on startup:

```
  Seeded 17 content pages from /path/to/wiki/content
```

The `?server=` query parameter tells the static app which FORGE API to call; it
defaults to `http://127.0.0.1:3000`. The UI uses hash routes
(`#/page/home`, `#/search?q=task`, `#/ask?question=...`), so the static server
does not need rewrite rules.

## Configuration

All configuration lives in [`forge.config.toml`](forge.config.toml):

```toml
[llm]
default = "mock"

[providers.mock]
type = "mock"
model = "mock-model"

[storage]
root = ".forge-data"

[server]
host = "127.0.0.1"
port = 3000
```

| Key | Purpose |
|-----|---------|
| `llm.default` | Provider used for `reason` / `classify` calls |
| `providers.*.type` | LLM provider (`mock`, `anthropic`, `openai`, etc.) |
| `providers.*.model` | Model ID for LLM calls |
| `providers.*.api_key` | API key — use `${ENV_VAR}` syntax to read from environment |
| `providers.*.timeout_secs` | Per-call timeout for LLM requests |
| `storage.root` | ReDB storage root, relative to the server's working directory |
| `server.host` / `server.port` | Bind address and port |

### Real LLM provider

Uncomment the `wiki-provider` block, set `[llm] default = "wiki-provider"`, and
export the key:

```toml
[providers.wiki-provider]
type = "anthropic"
model = "claude-sonnet-5-6"
api_key = "${ANTHROPIC_API_KEY}"
timeout_secs = 60
```

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
FORGE_CONFIG=wiki/forge.config.toml forge serve wiki/server.forge -s wiki/shared.forge
```

FORGE constructs every enabled provider at startup, so do not leave a real
provider active without its key. `FORGE_MOCK=1` sets the default provider to
`mock`; any other active provider blocks are still constructed.

The pinned core removed `[server.static]` and `FORGE_STATIC_ROOT` (#485); static
files are served separately as shown above.

## Content management

Wiki pages are Markdown files in `content/`:

```
content/
  home.md                   Landing page
  getting-started.md        Installation and first program
  principles.md             The 9 first principles
  roadmap.md                Development roadmap
  observer/
    schedules.md            Observer wake/schedule surface
  reference/
    task.md                 task primitive reference
    agent.md                agent primitive reference
    flow.md                 flow primitive reference
    pool.md                 pool primitive reference
    system.md               system primitive reference
    event.md                event primitive reference
    states.md               states primitive reference
    when.md                 when primitive reference
    pure.md                 pure primitive reference
    boundary.md             boundary primitive reference
    requires.md             requires primitive reference
    warden.md               warden primitive reference
```

On `forge serve`, every `.md` file under `content/` is stored recursively as
`page:<filename-stem>` in ReDB (subdirectories do not prefix the slug; e.g.
`content/reference/task.md` becomes `page:task`). Existing keys are overwritten
from the file on each start. The first Markdown `# H1` provides the page title
(`title_of`), falling back to the slug when no heading exists.

To add a page, create the Markdown file and restart the server. The sidebar is
populated dynamically from `GET /pages` — there is no hardcoded sidebar list to
edit. `content_manager` also demonstrates runtime CRUD with lifecycle states and
typed events, though the browser UI is read-only.

## Static front end

The browser app lives in `static/`:

```
static/
  index.html          Shell, sidebar, and accessible skip link
  css/style.css       Responsive light/dark styles (OS color-scheme)
  js/app.js           Hash router and API client
```

- **No framework, no CDN, no `innerHTML`**: server strings are rendered through
  DOM text nodes. Wiki-specific link rewriting lives in `js/app.js`; the shared
  Markdown renderer (`../../shared/markdown.js`, also used by forge-sensei)
  supports headings, lists, fenced code blocks with copy buttons, tables,
  blockquotes, bold/italic, inline code, and links.
- Links of the form `/docs?slug=<slug>` are rewritten to `#/page/<slug>`;
  external `http(s)` links open in a new tab with `rel="noopener noreferrer"`.
  Other schemes such as `javascript:` are rendered as plain text, and raw HTML
  in Markdown is displayed as text.
- Confidence is shown as a badge (`sure`, `unsure`, or `unknown`) with a
  descriptive tooltip.
- Routes: `#/page/<slug>` (defaults to `home`), `#/search?q=<query>`, and
  `#/ask?question=<question>`. Unknown routes show a not-found view.

## Endpoints

All six routes return typed JSON records (`Content-Type: application/json`).
The FORGE server also registers `POST /<endpoint>` and `POST /webhook/<endpoint>`
forms for endpoint calls.

| Route | Returns | Success | Errors |
|-------|---------|---------|--------|
| `/pages` | `PageList` | `200` `{pages, count, status: "ok"}` | — |
| `/page?slug=<slug>` | `Page` | `200` `{slug, title, content, status: "ok"}` | `400` `missing_slug`, `404` `not_found` |
| `/search?q=<query>` | `SearchResponse` | `200` `{query, results, confidence, status: "ok"\|"no_results"}` | `400` `empty_query` |
| `/ask?question=<q>` | `Answer` | `200` `{question, answer, confidence, sources, status: "ok"\|"unknown"}` | `400` `empty_question` |
| `/generate` | `GeneratedDocs` | `200` `{result, pages, confidence, status: "ok"\|"not_stored"}` | — |
| `/fact_check?slug=<slug>` | `FactCheck` | `200` `{slug, report, status: "ok"}` | `400` `missing_slug`, `404` `not_found` |

`/pages` returns `pages` sorted by slug; `count` is a JSON number. `/ask`
returns in `sources` only the page slugs the answer actually links to with
`/docs?slug=<slug>)` links; pages it does not link to are omitted, and an
answer that links no page has an empty `sources` list (the UI states that the
answer names no source page). `/generate` runs the `generate_docs` flow and
stores each generated page (`auto-reference`, `fact-check-report`) only when
that document's confidence is `sure` or `unsure`; it returns in `pages` only
the slugs actually stored, with the aggregate `confidence` and `status: "ok"`,
or an empty `pages` list, `confidence: "unknown"`, and `status: "not_stored"`
when no page was stored. Stored pages appear in `/pages` and the sidebar
immediately afterward. `/fact_check` returns the Markdown report in `report`.

Example calls:

```bash
curl -s 'http://127.0.0.1:3000/pages'
curl -s 'http://127.0.0.1:3000/page?slug=home'
curl -s 'http://127.0.0.1:3000/search?q=task'
curl -s 'http://127.0.0.1:3000/ask?question=What%20is%20a%20task%3F'
curl -s 'http://127.0.0.1:3000/fact_check?slug=home'
curl -s 'http://127.0.0.1:3000/generate'
```

### Response types

Defined in [`shared.forge`](shared.forge) (the `shared` boundary):

```forge
type Page          slug, title, content, status: Text
type PageSummary   slug, title: Text
type PageList      pages: PageSummary[], count: Number, status: Text
type SearchResponse query, results, confidence, status: Text
type Answer        question, answer, confidence, status: Text, sources: Text[]
type GeneratedDocs result: Text, pages: Text[], confidence: Text, status: Text
type FactCheck     slug, report, status: Text
```

## Confidence model

`reason` and `classify` return an uncertain `Text` carrying confidence
metadata: a measured value from the provider, or unknown when the provider
returns none. The tasks branch with `when result.sure`, `when result.unsure`,
and `else`, mapping the branch to the typed `confidence` field (`"sure"`,
`"unsure"`, `"unknown"`):

- **sure** — confidence is at least 0.8; the LLM answer is returned with
  `confidence: "sure"`.
- **unsure** — confidence is at least 0.5 and below 0.8; the answer is still
  returned, marked `confidence: "unsure"`.
- **else** — confidence is below 0.5 or unknown; search returns
  `status: "no_results"`; Q&A returns the fixed fallback answer, empty
  `sources`, `confidence: "unknown"`, and `status: "unknown"`.

FORGE does not expose the numeric confidence value to source code or to the
serialized JSON records, so the API exposes only the tier. Derived values keep
the lowest confidence of their inputs, and unknown stays unknown. The `mock`
provider reports a fixed 0.85 for `reason` and `classify` and an off-list
`classify` label has confidence 0.0; the logic test exercises the `sure`,
`unsure`, and `unknown` branches explicitly.

## Doc generation and fact checking

`GET /generate` triggers the `generate_docs` flow:

1. **scan_files** — passes the gathered page content into the flow
2. **extract_tasks / extract_agents / extract_flows** — three parallel LLM extractions
3. **generate_reference** — combines extractions into `page:auto-reference` and
   stores it only when the reference confidence is `sure` or `unsure`
4. **fact_check** — verifies the reference through a 3-worker majority pool and
   stores the report as `page:fact-check-report` only when the report confidence
   is `sure` or `unsure`; each worker checks the claim against the supplied
   document text
5. **publish** — emits `PageUpdated` for `auto-reference` only when it was
   stored, and returns `GeneratedDocs` listing only the stored pages

`GET /fact_check?slug=<slug>` verifies any page. `verify_document` extracts
claims, asks `fact_check_panel` (majority vote) for the consensus verdict,
collects individual worker answers from `fact_check_detail` (`all` strategy),
and classifies each verdict as PASS / NEEDS_REVIEW / FAIL.

With the mock provider the generated reference and fact-check report contain
placeholder `"mock response"` text, so use a real provider for meaningful
generated docs.

## Logic test

The task layer has a mock-run acceptance case in `validation.toml`
(`wiki_logic`), with expected output in [`../expected/wiki_logic.txt`](../expected/wiki_logic.txt):

```bash
FORGE_MOCK=1 FORGE_CONFIG=wiki/forge.config.toml \
  forge run --manifest wiki/test/forge.project.toml
```

It seeds two pages, covers `title_of` fallback, `get_page` (`ok` / `not_found` /
`missing_slug`), `list_pages` ordering and `list_page_slugs`, search empty/ok,
Q&A empty/ok plus cited-source filtering, `cited_sources` (cited, uncited, and
prefix slug cases), `finalize_answer` sure/unsure/unknown branches,
`generation_outcome` partial/empty confidence gating, and `verify_document`
mocking the report header and PASS row. The run writes the seeded test pages to
`.forge-data` under the current directory; use a temporary directory with
absolute paths, or clean `.forge-data` afterward, if you do not want them in
your local storage.

## Project structure

```
wiki/
  server.forge              JSON API, tasks, agents, flow, pools, warden, system
  shared.forge              Typed records, events, lifecycle state machine
  client.forge              Client-side boundary placeholder
  forge.config.toml         Provider, storage, and server config
  ARCHITECTURE.md           System diagrams, data flow, and primitive map
  README.md                 This file
  content/                  Markdown documentation pages (17 files)
  static/                   Static front end (no framework or CDN)
  test/
    logic_test.forge        Mock-run task coverage
    forge.project.toml      Manifest for the logic test
  .forge-data/              ReDB storage created at runtime (gitignored)
```

## Port notes (v0.3 / #485)

The v0.3 development line removed `Html`, `{!expr}` raw interpolation,
`markdown.render`, and server-side static file serving. This wiki now:

- returns typed JSON records from all endpoints and renders Markdown in the
  browser instead of on the server;
- serves `static/` with any static file server instead of `[server.static]`;
- uses `.sure` / `.unsure` / `else` confidence dispatch instead of the old
  text-marker `confidence_tier` heuristic;
- has no `--watch` flag (removed in the pinned core); restart `forge serve`
  after editing files under `content/`;
- does not include the old untyped semantic-search demo endpoints
  (`/api_embed`, `/api_semantic_search`) or the old HTML routes (`/home`,
  `/docs`, `/search_page`, `/ask_form`, `/ask_page`, `/admin_generate_docs`,
  `/admin_fact_check`). The semantic endpoints relied on an `[embeddings]`
  provider block and were separate from the UI; they can be restored as typed
  endpoints if needed.

Generated pages (`auto-reference`, `fact-check-report`) are stored in ReDB only
when their confidence is `sure` or `unsure` and persist across restarts until
overwritten by a later `/generate` call.
