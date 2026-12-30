# FORGE Sentinel

Repository health monitoring built in FORGE: a typed JSON API that inspects a
git repository (commits, velocity, branches, churn, codebase size, build
status), asks an LLM panel for a health verdict, and returns every field with an
explicit availability or confidence marker.

The FORGE server serves only JSON. A small dependency-free static page renders
the overview, commits, and insights, and links to the standalone
[Observer](../observer/README.md) for the agent tree, topology, and token-cost
views.

## Prerequisites

- **FORGE** from the current v0.3 development line (see the repository README
  for the pinned commit)
- **git** (the server inspects the repository in its working directory)
- **Python 3** (only for `python3 -m http.server` to serve the static files)
- **cargo** or another check command (optional — used for build status; a
  missing command is reported as unavailable)
- **Anthropic API key** (optional — only for real provider assessments)

The default configuration uses the `mock` LLM provider, so the app runs with no
API keys and no network calls.

## Quick start

From the repository root:

```bash
# Terminal 1 — FORGE JSON API (default http://127.0.0.1:3001)
FORGE_MOCK=1 forge serve sentinel/server.forge -s sentinel/shared.forge

# Terminal 2 — static files for both sentinel and observer
python3 -m http.server 8000 --directory .

# Open in browser
open 'http://127.0.0.1:8000/sentinel/static/?server=http://127.0.0.1:3001'
```

`forge serve` finds [`forge.config.toml`](forge.config.toml) next to
`sentinel/server.forge`. The server inspects the git repository in its working
directory (`git log`, `git rev-list`, `git branch`, `git diff`), so start it from
the repository you want to monitor. The default `src` directory and
`cargo check` command are relative to that directory as well; see
[Repository settings](#repository-settings).

The `?server=` query parameter tells the page which API to call and defaults to
`http://127.0.0.1:3001`. The page's Observer links use the relative path
`../../observer/static/?server=<encoded>#tree`, `#topology`, and `#costs`, which
is why the quick start serves the repository root. Pass
`&observer=<base-url>` to override that link base, for example when the sentinel
page is hosted elsewhere.

The pinned core removed `[server.static]` and `FORGE_STATIC_ROOT` (#485);
static files are served separately as shown above. Observer itself loads
DaisyUI, Tailwind CSS, and D3 from public CDNs; sentinel's own page loads
nothing external.

## Configuration

All configuration lives in [`forge.config.toml`](forge.config.toml):

```toml
[llm]
default = "mock"

[providers.mock]
type = "mock"
model = "mock-model"

[server]
host = "127.0.0.1"
port = 3001

[storage]
root = ".forge-data"

[skills]
skill_dirs = ["sentinel/skills"]
timeout_secs = 60
max_turns = 5
```

| Key | Purpose |
|-----|---------|
| `llm.default` | Provider used for `reason` / `classify` calls |
| `providers.*.type` | LLM provider (`mock`, `anthropic`, …) |
| `providers.*.model` | Model ID for LLM calls |
| `providers.*.api_key` | API key — `${ENV_VAR}` reads it from the environment |
| `providers.*.timeout_secs` | Per-call timeout for LLM requests |
| `storage.root` | ReDB storage root, relative to the server's working directory |
| `server.host` / `server.port` | Bind address and port |
| `skills.skill_dirs` | Skill directory for the `git_analysis` weekly report skill |
| `skills.timeout_secs` / `skills.max_turns` | Skill execution limits |

There is no `[server.static]` table; `sentinel/static/` is served by any static
file server.

### Real LLM provider

Uncomment the `sentinel-provider` block, set `[llm] default =
"sentinel-provider"`, and export the key:

```toml
[providers.sentinel-provider]
type = "anthropic"
model = "claude-sonnet-5-6"
api_key = "${ANTHROPIC_API_KEY}"
timeout_secs = 60
```

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
FORGE_CONFIG=sentinel/forge.config.toml forge serve sentinel/server.forge -s sentinel/shared.forge
```

FORGE constructs every enabled provider at startup, so do not leave a real
provider active without its key. `FORGE_MOCK=1` sets the default provider to
`mock`; any other active provider blocks are still constructed.

With the mock provider the assessor and analyst return `"mock response"`, which
is not a valid health label, so health stays `unknown/unknown`; the logic and
API checks therefore exercise the unknown and unavailable paths rather than
inventing a verdict.

## Repository settings

Every repository-specific assumption lives in one `repo_settings` task that
reads environment variables with defaults:

| Variable | Default | Used by |
|-----|---------|---------|
| `SENTINEL_BASE_BRANCH` | `development` | `git branch --no-merged <base>` (unmerged branch count) |
| `SENTINEL_SOURCE_DIR` | `src` | directory searched for source files |
| `SENTINEL_SOURCE_PATTERN` | `*.rs` | filename pattern for line counting |
| `SENTINEL_CHECK_COMMAND` | `cargo check` | build check command (120s timeout) |

None of these values are interpolated into a shell string: the branch is passed
as an argv element to `git`, the source directory and pattern are positional
arguments to a fixed `sh -c` script, and the check command is a fixed
configuration value. LLM output is never passed to a shell; the `exec >> reason`
analyses run fixed git commands and pipe their output to the model.

To monitor a different repository, run `forge serve` from that repository's
directory with absolute paths:

```bash
cd /path/to/repo
SENTINEL_BASE_BRANCH=main SENTINEL_SOURCE_DIR=lib SENTINEL_SOURCE_PATTERN='*.rb' \
  SENTINEL_CHECK_COMMAND='bundle exec rake test' \
  FORGE_CONFIG=/path/to/sentinel/forge.config.toml \
  forge serve /path/to/sentinel/server.forge -s /path/to/sentinel/shared.forge
```

The configured `skill_dirs` is resolved relative to the server's working
directory, so the target repository needs the skill directory at the configured
path (`sentinel/skills` by default) or a copied config with an absolute
`skill_dirs` entry.

## Endpoints

All four routes return typed JSON records (`Content-Type: application/json`)
and succeed with HTTP `200`. They take no parameters. The FORGE server also
registers `POST /<endpoint>` and `POST /webhook/<endpoint>` forms for endpoint
calls.

| Route | Returns | Fields |
|-------|---------|--------|
| `/overview` | `Overview` | `health`, `commits_this_week`, `unmerged_branches`, `codebase_size`, `latest_insight`, `status: "ok"` |
| `/recent_commits` | `RecentCommits` | `commits` (up to 10 newest), `available`, `status: "ok" \| "unavailable"` |
| `/scan` | `ScanReport` | `result`, `health`, `analysis`, `status: "ok"` |
| `/insights` | `Insights` | `latest`, `analysis`, `status: "ok"` |

Example calls:

```bash
curl -s 'http://127.0.0.1:3001/overview'
curl -s 'http://127.0.0.1:3001/recent_commits'
curl -s 'http://127.0.0.1:3001/scan'
curl -s 'http://127.0.0.1:3001/insights'
```

`/overview` reads live git metrics every call and returns the stored health
verdict and latest stored insight (from the previous scan, if any).
`/recent_commits` lists the current branch's newest commits with short hash,
subject, author, and relative age. `/scan` runs the scan flow synchronously and
returns its result string, the normalized health record, and the stored
analysis summary; the analyst's insight is written asynchronously after the
flow emits `ScanComplete`, so poll `/insights` (or refresh `/overview`) for it.
`/insights` returns the analyst's latest stored insight and the last stored
analysis summary.

### Response types

Defined in [`shared.forge`](shared.forge) (the `shared` boundary):

```forge
type RepoSettings    base_branch, source_dir, source_pattern, check_command: Text
type Metric          value: Text, available: Bool
type Health          label: Text, confidence: Text
type Insight         text: Text, confidence: Text, available: Bool
type Overview        health: Health, commits_this_week: Metric,
                     unmerged_branches: Metric, codebase_size: Metric,
                     latest_insight: Insight, status: Text
type Commit          hash, message, author, age: Text
type RecentCommits   commits: Commit[], available: Bool, status: Text
type TextSample      text: Text, available: Bool
type ScanReport      result: Text, health: Health, analysis: Insight, status: Text
type Insights        latest: Insight, analysis: Insight, status: Text
```

`TextSample` is the task-layer type for the raw churn and build-status
measurements; the flow formats it into the `Text` analysis summary before
publishing, so it is not part of an endpoint response.

## Honesty model: availability and confidence

The API never turns an unreadable measurement into `0` and never invents a
confidence tier:

- **Metrics are tri-state in effect.** `Metric{value, available}` marks a
  readable number with `available: true`, including a real zero
  (`{value: "0", available: true}`). A failed or missing measurement returns
  `{value: "", available: false}`. The page renders `unavailable` and never
  shows `0` for it. Concretely:
  - commits this week — `git rev-list --count --since=7.days HEAD`; a failing
    repository or command is unavailable;
  - unmerged branches — `git branch --no-merged <base_branch>`; success with no
    lines is a real `0`, a bad base branch is unavailable;
  - codebase size — line count of files matching the source pattern under the
    source directory; a missing directory is unavailable, an empty matching set
    is a real `0`.
- **Build status** is `passing` when the check command exits successfully,
  `failing` when it exits non-zero, and unavailable when the command cannot be
  found (exit `127`). It runs with a 120s timeout.
- **Recent commits** carry `available` separately: a failed `git log` returns
  an empty list with `available: false` and `status: "unavailable"`, while a
  successful call with no output returns `available: true`.
- **Health labels are validated.** `health_label` accepts only `healthy`,
  `degraded`, and `critical`; anything else becomes `unknown`. `health_record`
  then checks the model confidence tier: only `sure` and `unsure` are carried
  through, and an `unknown` label always has `confidence: "unknown"`.
  `health_assessor` marks an unreliable `reason` assessment as `unknown` and
  validates the `classify` label; `classify_health` uses the same
  confidence-and-label gate for a single classification. The majority pool's
  fallback returns `unknown`, never a default `healthy`.
- **Insights carry their own confidence.** `confidence_tier` maps the model
  result to `sure`, `unsure`, or `unknown`, and `analyst` stores that tier next
  to the insight text. A missing insight is `{text: "", confidence: "unknown",
  available: false}`; stored text without a valid stored tier is returned as
  `available: true` with `confidence: "unknown"` rather than guessing.
- **Failed analyses are distinct from real results.** The `exec >> reason`
  tasks only pipe command output on a confident command result; a failed
  command produces `Could not analyze …: <stderr>` and lowers the combined
  analysis confidence to `unknown`, while a successful command with short
  history (for example `git diff --stat HEAD~10` in a repository with fewer
  than 11 commits) also reports the failure text instead of an empty result.
  The `analysis` field in `/scan` and `/insights` is therefore still available
  as text, with `confidence` reflecting the weakest component.

`/scan` and `/insights` readers validate the stored label and confidence
independently, so older storage entries written without a confidence key render
as `label/unknown` (or `unknown/unknown` when the label itself is off-list).

## How a scan works

`GET /scan` runs the `repo_scan` flow:

1. **gather_git** — `get_recent_commits`, `get_commit_velocity`,
   `get_branch_hygiene`, formatted by `git_signals`.
2. **gather_metrics** — `get_code_churn`, `get_codebase_size`,
   `get_build_status`, formatted by `metrics_signals`.
   Stages 1 and 2 have no dependency between them, so FORGE runs them in the
   same parallel wave.
3. **analyze** — `analyze_velocity`, `analyze_churn`, and `analyze_branches`
   each run a fixed `exec` git command and pipe the output into `reason`; the
   three model texts are combined into one analysis summary.
4. **score** — `health_panel("assess", signals)` asks a three-worker majority
   pool of `health_assessor` agents (30s timeout, `health_fallback` returning
   `unknown`) and normalizes the winning label with `health_record`.
5. **publish** — stores the signals, normalized health label and confidence,
   analysis summary and tier, emits `ScanComplete`, and returns
   `Scan complete — health: <label> (<confidence>)`.

The `git_inspector` agent also exposes an `on scan` handler that gathers the
same metrics, stores the same keys, emits `ScanComplete`, and updates its
persistent memory (`scan_count`, `last_health`, `commit_velocity`); its `on
start` initializes `last_health` to `unknown` and `commit_velocity` to
`unavailable`. The `analyst` agent subscribes to `ScanComplete`: it asks
`reason` for a 2–3 sentence insight, derives the confidence tier, stores
`insight:latest` and `insight:confidence`, and updates its persistent memory.
The `sentinel_supervisor` warden supervises both agents with restart/nudge/
escalation policies, and the `repo_sentinel` system wires `inspector >> analyst`.

The `git_analysis` skill (`sentinel/skills/git-analysis/SKILL.md`) is exposed
through the `deep_analysis` task, which returns the weekly report on `sure`,
prefixes `Partial analysis:` on `unsure`, and reports the analysis as
unavailable on failure. It is retained for skill-bridge use and is not part of
the default scan flow.

Stored keys in `.forge-data` (ReDB, relative to the server's working
directory): `scan:latest`, `health:label`, `health:confidence`,
`analysis:latest`, `analysis:confidence`, `insight:latest`,
`insight:confidence`. They persist across restarts until a later scan
overwrites them.

## Static front end

The browser app lives in `static/`:

```
static/
  index.html          Page shell and accessible headings/table/nav
  css/style.css       Responsive light styles
  js/app.js           Fetch, rendering, scan and insight polling
```

- **No framework, no CDN, no `innerHTML`**: every server string (including
  insight text and commit messages) is rendered through `textContent`, so HTML
  in data is displayed as text.
- The overview shows the health badge and confidence, the three metrics
  (`unavailable` plus `not readable from this repository` when `available` is
  false), and the latest insight. Recent commits are a table of at most 10
  rows; the insights section shows the analyst insight and the last analysis
  summary with their confidence tiers.
- **Run scan** calls `/scan`, shows the returned result and health, polls
  `/insights` for the asynchronous analyst insight, then refreshes the
  overview, commits, and insights. If the API is unreachable, the status line
  reports the failure and the page shows `unknown`/`unavailable` values instead
  of stale placeholders or zeros.
- Observer links point at `../../observer/static/?server=<encoded>#tree`,
  `#topology`, and `#costs`; the Observer connects to the same server URL for
  its runtime introspection views.

## Logic test

The task layer has a mock-run acceptance case in `validation.toml`
(`sentinel_logic`), with expected output in
[`../expected/sentinel_logic.txt`](../expected/sentinel_logic.txt):

```bash
FORGE_MOCK=1 FORGE_CONFIG=sentinel/forge.config.toml \
  forge run --manifest sentinel/test/forge.project.toml
```

It covers `repo_settings` defaults, health normalization (`healthy`,
`degraded`, off-list, `unknown`, failed command), confidence-tier mapping, the
`health_panel` pool and its timed-out fallback, failed vs real-zero metrics,
`get_codebase_size` on a missing source directory, `count_lines`, and label/
confidence helpers. The manifest resolves the `git_analysis` skill through
`[skills] git_analysis = { path = "../skills/git-analysis" }`, so the test
checks against the same three files as the server. It only runs fixed `sh`
commands and task/pure logic: it writes no storage data, needs no git
repository, and does not invoke the build check command.

## API check

```bash
FORGE=/path/to/forge python3 scripts/check_sentinel_api.py
```

[`scripts/check_sentinel_api.py`](../scripts/check_sentinel_api.py) creates a
temporary git repository under `.cache/` (11 commits on `development`,
`src/main.rs` with four lines, one unmerged branch), starts `forge serve` there
with the mock provider, and checks all four endpoints: HTTP statuses, JSON
field names and types, unavailable states before a scan, `11`/`1`/`4` live
metrics, the 10 newest commits, the synchronous scan result and normalized
health, the stored analysis, the asynchronously stored analyst insight, and the
post-scan `/overview`. It stops the server and removes the temporary directory
even on failure. The CI workflow runs it after the wiki API check.

## Project structure

```
sentinel/
  server.forge              JSON API, tasks, agents, flow, pool, warden, system
  shared.forge              Typed records, events, lifecycle state machine
  forge.config.toml         Provider, storage, server, and skill config
  README.md                 This file
  skills/
    git-analysis/SKILL.md   Weekly repository health report skill
  static/
    index.html              Static page shell
    css/style.css           Page styles
    js/app.js               Overview, commits, insights, scan polling
  test/
    logic_test.forge        Mock-run task coverage
    forge.project.toml      Manifest for the logic test
  .forge-data/              ReDB storage created at runtime (gitignored)
```

## Port notes (v0.3 / #485)

The v0.3 development line removed `Html`, `{!expr}` raw interpolation,
`markdown.render`, and server-side static file serving. This sentinel now:

- returns typed records (`Overview`, `RecentCommits`, `ScanReport`, `Insights`)
  instead of `Html` pages or untyped `Text` bodies;
- drops the old HTML helpers (`sentinel_head`, `nav_bar`, `page_layout`,
  `health_badge`, `metric_card`, `commit_row`, `insight_card`, `observer_body`,
  `topology_body`, `costs_body`) and the old HTML endpoints (`/home`,
  `/dashboard`, `/scan_now`, `/insights` page, `/observer`, `/topology`,
  `/costs`) as well as the untyped `/api_health` and `/api_commits` endpoints
  (replaced by `/overview` and `/recent_commits`);
- drops the old duplicated observer/costs/topology JavaScript and its static
  assets (`static/js/costs.js`, `static/js/topology.js`); the standalone
  Observer showcase now serves those views, and the sentinel page links to it;
- drops the unused `ScanResult` type from `shared.forge` and the obsolete
  `last_scan_time` memory field from `git_inspector`; `last_health` now starts
  as `unknown` instead of `healthy`;
- normalizes health before publishing and stores health/analysis/insight
  confidence tiers; an unreadable measurement is `available: false` instead of
  a fabricated zero, and legacy stored entries without a confidence key are
  reported with `confidence: "unknown"`;
- serves `static/` with any static file server and links to
  `../../observer/static/` for the observer, topology, and costs views;
- updates startup comments and paths from `examples/sentinel/...` to
  `sentinel/...` and has no standalone `fn main` demo output.
