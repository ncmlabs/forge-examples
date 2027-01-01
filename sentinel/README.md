# FORGE Sentinel

Repository health monitoring built in FORGE: a typed JSON API that inspects a
git repository (commits, velocity, branches, churn, codebase size, build
status), asks an LLM panel for a health verdict, and returns every field with an
explicit availability or confidence marker. The server serves only JSON; a
dependency-free static page renders the overview, commits, and insights and
links to the standalone [Observer](../observer/README.md).

Requires a FORGE binary from the v0.3 line, git (the server inspects its working
directory), and Python 3 for static serving. `cargo` or another check command is
optional; the default mock provider needs no key or network.

## Quick start

From the repository root:

```bash
# Terminal 1 — JSON API (default http://127.0.0.1:3001)
FORGE_MOCK=1 forge serve sentinel/server.forge -s sentinel/shared.forge
# Terminal 2 — static files (root includes observer/static)
python3 -m http.server 8000 --directory .
open 'http://127.0.0.1:8000/sentinel/static/?server=http://127.0.0.1:3001'
```

`forge serve` finds [`forge.config.toml`](forge.config.toml) next to
`sentinel/server.forge` and inspects the git repository in its working
directory. `?server=` selects the API (default `http://127.0.0.1:3001`);
Observer links use `../../observer/static/` and accept `&observer=<base-url>`.

## Configuration

`forge.config.toml` holds the provider (`mock` by default; commented Anthropic
block), ReDB storage (`.forge-data`), server bind, and `[skills]`
(`skill_dirs = ["sentinel/skills"]`). For a real provider, uncomment the block,
set `[llm] default = "sentinel-provider"`, and export `ANTHROPIC_API_KEY`; do
not enable a real provider without its key because every configured provider is
constructed at startup. With mock, the off-list `"mock response"` classification
has confidence 0.0, so health stays `unknown/unknown`, exercising
unavailable/unknown paths instead of inventing a verdict.

`repo_settings` reads `SENTINEL_BASE_BRANCH` (`development`),
`SENTINEL_SOURCE_DIR` (`src`), `SENTINEL_SOURCE_PATTERN` (`*.rs`), and
`SENTINEL_CHECK_COMMAND` (`cargo check`). Values are argv elements or fixed
script arguments, never interpolated into a shell; LLM output is never executed.
To monitor another repository, start `forge serve` there with an absolute config
path and a `skill_dirs` pointing at an existing skill directory.

## Endpoints

All routes return typed JSON (`Content-Type: application/json`), HTTP 200, with
no parameters. FORGE also registers `POST /<endpoint>` and
`POST /webhook/<endpoint>`.

| Route | Returns | Fields |
|-------|---------|--------|
| `/overview` | `Overview` | `health`, `commits_this_week`, `unmerged_branches`, `codebase_size`, `latest_insight`, `status: "ok"` |
| `/recent_commits` | `RecentCommits` | `commits` (up to 10 newest), `available`, `status` |
| `/scan` | `ScanReport` | `result`, `health`, `analysis`, `status` |
| `/insights` | `Insights` | `latest`, `analysis`, `status` |

`/overview` returns live git metrics plus stored health/insight;
`/recent_commits` lists the current branch's newest commits; `/scan` runs
`repo_scan` synchronously and stores the analyst insight asynchronously after
`ScanComplete`; `/insights` returns the latest stored insight and analysis.
Types in [`shared.forge`](shared.forge): `RepoSettings`, `Metric`, `Health`,
`Insight`, `Overview`, `Commit`, `RecentCommits`, `TextSample`, `ScanReport`,
`Insights`.

## Honesty model

The API never turns an unreadable measurement into `0` or invents a tier:

- **Metrics are tri-state in effect.** `available: true` includes real zeros;
  failures/missing measurements return `{value: "", available: false}`. Commits
  this week uses `git rev-list --count --since=7.days HEAD`; unmerged branches
  uses `git branch --no-merged <base>` (bad base unavailable); codebase size
  counts matching source files (missing directory unavailable). Build status is
  `passing`, `failing`, or unavailable when the command is missing (120s
  timeout). **Recent commits** have `available: false` with `status:
  "unavailable"` when `git log` fails.
- **Health labels are validated.** Only `healthy`, `degraded`, `critical`
  survive; anything else becomes `unknown` with confidence `unknown`. Only
  `sure`/`unsure` tiers pass through; the majority pool fallback returns
  `unknown`, never `healthy`. Model answers without measured confidence are
  unknown and take the `else` fallback.
- **Insights carry their own confidence.** `confidence_tier` maps model output
  to `sure`, `unsure`, or `unknown` (unreliable or unmeasured confidence is
  `unknown`); missing insight is
  `{text: "", confidence: "unknown", available: false}`; stored text without a
  valid tier is `available: true, confidence: "unknown"`.
- **Failed analyses are distinct.** `exec >> reason` pipes output only on a
  confident result; failures produce `Could not analyze …: <stderr>` with
  `unknown` confidence. Readers validate stored labels/tiers independently, so
  legacy entries render as `label/unknown` or `unknown/unknown`.

## How a scan works

`GET /scan` runs `repo_scan`: `gather_git` (recent commits, velocity, branch
hygiene, `git_signals`) and `gather_metrics` (churn, codebase size, build
status, `metrics_signals`) run in one parallel wave; `analyze` pipes three fixed
`exec` git commands into `reason`; `score` runs `health_panel("assess",
signals)` — a three-worker majority pool (`health_assessor`, 30s timeout,
`health_fallback` returning `unknown`) — normalized via `health_record`;
`publish` stores signals, health, and analysis, emits `ScanComplete`, and
returns `Scan complete — health: <label> (<confidence>)`.

`analyst` subscribes to `ScanComplete` and stores
`insight:latest`/`insight:confidence`; `repo_sentinel` wires
`git_inspector >> analyst` under `sentinel_supervisor`. `git_inspector` also
has an `on scan` handler; `git_analysis` is exposed via `deep_analysis` (not
part of the default scan). Other stored keys: `scan:latest`, `health:label`,
`health:confidence`, `analysis:latest`, `analysis:confidence`.

## Static front end

`static/` contains `index.html`, `css/style.css`, and `js/app.js` (fetch,
rendering, scan and insight polling). There is no framework, CDN, or `innerHTML`:
server strings render through `textContent`. The page shows the health badge and
confidence, three metrics (`unavailable` plus `not readable from this
repository`), latest insight, up to 10 recent commits, and insight/analysis
confidence tiers. **Run scan** calls `/scan`, polls `/insights`, then refreshes;
an unreachable API reports the failure and shows `unknown`/`unavailable`.

## Tests and structure

```bash
FORGE_MOCK=1 FORGE_CONFIG=sentinel/forge.config.toml \
  forge run --manifest sentinel/test/forge.project.toml
FORGE=/path/to/forge python3 scripts/check_sentinel_api.py
```

`sentinel_logic` ([expected output](../expected/sentinel_logic.txt)) covers
settings defaults, health normalization, confidence tiers, the panel pool and
timeout fallback, failed vs real-zero metrics, missing source directory, line
counting, and label/confidence helpers. The API check creates a temporary git
repository (11 commits, one unmerged branch, 4-line `src/main.rs`) and verifies
all four endpoints, unavailable states, live metrics, scan result, and
asynchronously stored insight.

```
sentinel/
  server.forge              JSON API, tasks, agents, flow, pool, warden, system
  shared.forge              Typed records, events, lifecycle state machine
  forge.config.toml         Provider, storage, server, and skill config
  skills/git-analysis/      Weekly repository health report skill
  static/                   Static page (no external assets)
  test/                     Mock-run logic test and manifest
```

The v0.3 port replaced the removed `Html`/`markdown.render`/static-serving stack
with typed JSON records, dropped the old HTML helpers/endpoints and duplicated
observer assets, added availability/confidence markers, and moved
observer/topology/cost views to the Observer showcase.
