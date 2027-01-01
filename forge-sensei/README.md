# FORGE Sensei

A FORGE language learning agent: a typed JSON server (ask, code review,
ingestion, learning, assessment), a CLI client, and a dependency-free static
page. It shows agents, flows, typed records, lifecycle states, knowledge
recall/store, confidence tiers, and honest unavailable results.

## Quick start

From the repository root:

```bash
# FORGE JSON API (server/forge.config.toml is auto-discovered; default mock provider)
FORGE_MOCK=1 forge serve forge-sensei/server/web.forge \
  -s forge-sensei/shared/types.forge \
  -s forge-sensei/shared/events.forge \
  -s forge-sensei/shared/states.forge \
  -s forge-sensei/server/tasks.forge \
  -s forge-sensei/server/flows.forge \
  -s forge-sensei/server/agent.forge

# Static page (serve the repository root so ../../shared/markdown.js resolves)
python3 -m http.server 8000 --directory .
# open http://127.0.0.1:8000/forge-sensei/static/?server=http://127.0.0.1:3000
```

The server default bind is `127.0.0.1:3000`; `[llm]` defaults to `mock`, with a
commented real-provider example in
[`server/forge.config.toml`](server/forge.config.toml). The static page uses
`?server=` (default `http://127.0.0.1:3000`) and renders all text through DOM
text nodes and the shared Markdown renderer in `shared/markdown.js`.

## JSON API

Typed records live in [`shared/types.forge`](shared/types.forge). Validation
failures return an honest typed record with HTTP `400`. `POST` endpoints accept
form-encoded bodies or JSON objects (JSON arrays where noted); `GET` endpoints
accept query params.

| Route | Parameters | Returns | Notes |
|-------|------------|---------|-------|
| `GET/POST /api/status` | — | `ApiStatus{status}` | Level, mastery percentage, interactions |
| `POST /api/ask` | `question: Text` | `QueryResult{answer, confidence_tier, sources_used}` | Empty question → 400; tier `sure\|unsure\|unknown` comes from model confidence; `sources_used` is 1 when confidence recalled context |
| `POST /api/review` | `code: Text` | `ApiTextResult{result}` | Empty code → 400; unsure review is prefixed "Uncertain review:"; unknown is reported honestly |
| `POST /api/ingest` | `document_path: Text` | `ApiTextResult{result}` | Accepted for asynchronous ingestion; empty path → 400 |
| `POST /api/ingest-fact` | `category: Text, fact: Text` | `ApiTextResult{result}` | Accepted and queued as `LearnedInsight`; empty fields → 400 |
| `POST /api/learn-from-session` | `question: Text, resolution: Text` | `ApiTextResult{result}` | Extracts a lesson; low-confidence lessons are not learned; reports confidence tier |
| `GET/POST /api/assess-detailed` | `test_input: Text, expected: Text` | `AssessmentResult` | `status`: `ok\|unavailable\|invalid`; `confidence_tier`: `sure\|unsure\|unknown`; `passed` meaningful only when `status == "ok"` |
| `POST /api/batch-assess` | JSON `tests: Text[], expectations: Text[]` | `AssessmentResult` | Empty/mismatched/>50 → 400; only made assessments count toward mastery |
| `POST /api/self-assess` | — | `ApiTextResult{result}` | Runs the 5-test curriculum; reports honestly when no assessment could be made |
| `POST /api/update-mastery` | `score: Number` | `ApiTextResult{result}` | Sets mastery externally (0–100); out of range → 400 |
| `POST /api/deep-dive` | `topic: Text` | `ApiTextResult{result}` | HTTP reports that it does not spawn a specialist; empty topic → 400 |
| `POST /webhook/webhook_ingest` | JSON `category, fact` | `text/plain` | Requires `Content-Type: application/json`; rejected otherwise |
| `POST /webhook/webhook_learn` | JSON `question, resolution` | `text/plain` | Requires `Content-Type: application/json` |

Examples:

```bash
curl -s http://127.0.0.1:3000/api/status
curl -s -X POST http://127.0.0.1:3000/api/ask --data-urlencode 'question=What is a task?'
curl -s -X POST http://127.0.0.1:3000/api/review --data-urlencode $'code=pure bad\n  do\n    give 1'
curl -s -X POST http://127.0.0.1:3000/api/update-mastery --data-urlencode 'score=55'
```

`api_ingest` and `api_learn_from_session` return acceptance wording (`Accepted …`),
not claims that storage already completed. Knowledge is absorbed asynchronously
by the agent into `~/.forge/sensei/knowledge.json`; `api_ingest-fact` and
session learning emit events for that handler. Mastery is **set from outside**
through `api_update_mastery` (or the agent's direct `update_mastery` handler);
the server does not invent mastery from unassessable inputs. An assessment that
could not be made has `status: "unavailable"`, is excluded from mastery math,
and does not lower mastery. Batch/self assessment only records mastery and emits
`AssessmentCompleted` when at least one assessment was made.

## Static page

[`static/index.html`](static/index.html), [`static/css/style.css`](static/css/style.css),
and [`static/js/app.js`](static/js/app.js) provide status, ask, and review
forms with confidence badges, error/unreachable states, and safe Markdown
rendering. The page has no CDN or framework and uses `textContent`/DOM nodes
only. Mastery is displayed read-only; set it through `api_update_mastery`.

## CLI client

[`client/client.forge`](client/client.forge) exposes `check`, `status`, `query`,
`review`, `ingest`, `ingest_fact`, `learn_from_session`, `deep_dive`,
`assess_detailed`, and `update_mastery` (agent CLI handlers). It uses
`FORGE_SENSEI_SERVER` (default `http://127.0.0.1:3000`) and form-encodes `%`, `&`
and `+` in user values because FORGE's `web.post` sends `text/plain` without a
URL-encoding builtin. Build it with `forge build forge-sensei/client -o <bin>`.

## Scripts and installation

All scripts resolve paths from their own location; build scripts use `FORGE`
env (or `forge` from `PATH`). Installation layout is unchanged:
`~/.forge/sensei/` (config, binaries, knowledge) and `~/.forge/bin/` wrappers.

| Script | Purpose |
|--------|---------|
| `build-sensei.sh` | Hash-checked `forge build` of server/client into `forge-sensei/bin/` |
| `consult-sensei.sh` | PreToolUse hook: consults the client `review` for `.forge` edits (5-min cache) |
| `install-sensei.sh` | Builds and installs wrappers/config to `~/.forge/`; `--skip-pretrain`, `--force-config`, `--uninstall` |
| `install-sensei-server.sh` | Wrapper for `forge-sensei-server` install/start/stop/restart/status/uninstall |
| `pretrain-sensei.sh` | Ingests this repository's `.forge` and `.md` files via the client; `--dry-run`, `--force`, sha256 manifest |
| `sensei-cache.sh` | `clean` / `reset` / `stats` for knowledge, hook cache, build hash, manifest |
| `sensei-smoke-test.sh` | Client smoke checks against a running server (`FORGE_SENSEI_SERVER`) |
| `sensei-e2e-test.sh` | Self-contained mock-server E2E: starts `forge serve`, checks API, webhooks, client, async knowledge |

The old `sensei-cron.sh` and `sensei-assess.sh` were removed: scheduled
self-assessment now lives in the agent's `self_assess` timer, and the
conformance-corpus assessment belongs to the FORGE repository, not this one.

## Limits and tests

- The mock provider returns `"mock response"` for `reason` and `classify`. Its
  `classify` answer is not in the offered category list, so its confidence is
  0.0 and the `else` fallback (`"GENERAL"` for recall categories) runs. Model
  answers without measured confidence are unknown and take the `else` branch.
  Real answers need a real provider configured in `forge.config.toml`.
- `api_deep_dive` does not spawn a specialist over HTTP; spawning is available
  only through the agent's direct `deep_dive` handler. Agent lifecycle handlers
  (`review`, `deep_dive`, `batch_assess`, `update_mastery`) are reached through
  agent dispatch, not HTTP endpoints; `api_update_mastery` stores the external
  score/level directly.
- `ingest`/`learn` handlers update the knowledge store asynchronously; use the
  `~/.forge/sensei/knowledge.json` file or `/api/status` to observe state.
- Static pages must be served from the repository root so
  `shared/markdown.js` is reachable.

```bash
# logic coverage (warning-free mock run)
FORGE_MOCK=1 FORGE_CONFIG=forge-sensei/server/forge.config.toml \
  forge run --manifest forge-sensei/test/forge.project.toml

# API smoke test (temporary HOME/cwd, starts/stops mock server)
FORGE=/path/to/forge python3 scripts/check_sensei_api.py

# self-contained E2E (includes CLI client)
FORGE=/path/to/forge bash forge-sensei/scripts/sensei-e2e-test.sh
```

```
forge-sensei/
  shared/          types.forge, events.forge, states.forge
  server/          web.forge (API/webhooks), tasks.forge, flows.forge, agent.forge, forge.config.toml
  client/          client.forge
  static/          index.html, css/style.css, js/app.js
  test/            logic_test.forge, forge.project.toml
  scripts/         build, install, pretrain, hook, cache, smoke, e2e
```
