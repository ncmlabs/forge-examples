# forge-examples

Runnable examples and showcases for [FORGE](https://github.com/ncmlabs/forge),
an agent-native programming language. Core keeps only the minimal examples its
conformance suite and docs need (`basics`, `errors`, `llm`); the showcases live
here so people and agents can browse and copy them.

Start with [`guarantees/`](guarantees/README.md): five pairs of small programs
that show what FORGE checks or enforces.

These folders were imported from `ncmlabs/forge` `examples/` at commit
`26b2219`, then ported to the v0.3 JSON/static architecture, and are validated
by `validation.toml`.

## CI and FORGE versions

CI validates the examples in one job whose FORGE revision depends on the event
that started it:

- **Pull requests and pushes to `main`**: checks out the fixed commit in
  `FORGE_PINNED`, verifies the checked-out SHA, prints it, builds FORGE from
  source with stable Rust, runs the validator self-tests, validates all
  examples, and runs the wiki, sentinel, and sensei API smoke tests.
- **Nightly (`schedule`) and manual (`workflow_dispatch`)**: checks out the
  latest tip of the `development` branch, prints the commit used, and runs the
  same build, self-tests, and validation. A broken example fails the job; it is
  not allowed to pass silently.

Cache keys include the selected channel (`pinned` or `development`), and each
channel restores only its own keys, so a nightly build never writes into a
cache entry that the fixed-commit validation reads. The pinned commit lives in
one place:

```yaml
# .github/workflows/validate.yml
env:
  FORGE_REPO: https://github.com/ncmlabs/forge.git
  FORGE_PINNED: a274516680e2069baf878e15fa6a99c658526bf0
```

The v0.2.0 release binary is no longer used by validation: the examples target
the v0.3 development line, where the `Html` type and static web stack were
removed ([ncmlabs/forge#485](https://github.com/ncmlabs/forge/issues/485)).
The last commit validated with v0.2.0 is
`5351e0058caead376926616111c21b59aa9601b8`.

## Layout

| Folder | What it shows |
| --- | --- |
| `agents/` | Agent showcases and smoke tests: debate/fact-check pool/support/toolkit agents, Slack responder and adapter, inbound triager, approval gate, PR review bot, clone-dev walking skeleton, mastermind pattern, PR history miner, dev-cycle and wake-rehydration smokes. |
| `command/` | `command` and `exec` intrinsic acceptance examples: argv, env, workdir, timeouts, background+cancel, stderr, failures, plus exec and skill composition. |
| `expected/` | Expected run output, one `<case name>.txt` file per `run = "mock"` or `run = "test"` case. |
| `forge-sensei/` | FORGE language learning agent: typed JSON API (ask, review, ingest, learn, assessment, external mastery), dependency-free static page, agent/flows/tasks, CLI client, and install/pretrain/hook/cache/test scripts. |
| `guarantees/` | Five pairs of small programs showing what FORGE checks or enforces: confidence dispatch, the pure/task boundary, checked commands, warden supervision, and recorded tests. |
| `observer/` | Static single-page runtime inspector that connects to any running FORGE server's `/__forge/*` endpoints and SSE trace — wardens, confidence, token economy, stuck detection, knowledge stores. Served with any static file server; no FORGE wrapper server. |
| `sentinel/` | Typed JSON repository-health API (git metrics, health panel, `exec >> reason` analysis, `repo_scan` flow, analyst insight) with a dependency-free static page and links to the Observer views; exercises exec, the skill bridge, pools, agents, and `>>` composition. |
| `server/` | Smallest HTTP server: one `endpoint` backed by a task. |
| `session/` | Session intrinsics: status, hooks, isolate (git-worktree sandbox), placeholder lifecycle, verification contracts and contradiction detection, plus live Claude/Codex engine variants. |
| `scripts/` | `validate.py` (example validator), `test_validate.py` (its self-tests), `api_check.py` (shared `forge serve` smoke-test helpers), `check_wiki_api.py` (wiki JSON API smoke test), `check_sentinel_api.py` (sentinel JSON API smoke test), and `check_sensei_api.py` (sensei JSON API smoke test). |
| `skill_project/` | Project-level skill declarations in `forge.project.toml`. |
| `skills/` | Skill trees used by the examples (`slack`, `github`, `ollama`) plus a GitHub-skill demo driving `gh` CLI operations. |
| `tictactoe/` | Multi-agent tic-tac-toe game system (platform, room agent, AI opponent, matchmaking). `platform.forge` has a deterministic `pure first_free_cell` fallback (`-1` on a full board) and a tagged `check_winner` result; `tictactoe/test` mock-runs the game logic. |
| `wiki/` | A documentation wiki built entirely in FORGE: typed JSON API plus a dependency-free static front end for browsing, confidence-gated search, Q&A, generated reference docs, and fact-check reports. |

## Running an example

Grab a FORGE binary (or build one from the FORGE `development` branch with
stable Rust) and run from the repo root:

```bash
# type-check one file, or a whole multi-file project
forge check agents/debate.forge
forge check tictactoe/platform.forge tictactoe/room_agent.forge \
  tictactoe/ai_opponent.forge tictactoe/matchmaking.forge --merge

# execute with the mock provider — no API keys, no network
FORGE_MOCK=1 forge run command/command_success.forge

# execute a multi-file project through its manifest
FORGE_MOCK=1 forge run --manifest tictactoe/forge.project.toml
```

## Validating the examples

The validator uses only the Python standard library (3.11+ for `tomllib`) and
the `FORGE` binary:

```bash
python3 scripts/test_validate.py
FORGE=/path/to/forge python3 scripts/validate.py
FORGE=/path/to/forge python3 scripts/check_wiki_api.py
FORGE=/path/to/forge python3 scripts/check_sentinel_api.py
FORGE=/path/to/forge python3 scripts/check_sensei_api.py
```

`scripts/test_validate.py` runs the validator against a fake `forge` executable
to exercise its failure modes: wrong mock output, an unlisted `.forge` file, an
unexpected warning in a mock case, an expected diagnostic that does not match,
`run = "test"` replay output with `--fixtures`, and a missing recorded response.

`scripts/check_wiki_api.py` starts `forge serve` for the wiki with the mock
provider in a temporary directory, then verifies all six JSON endpoints
(status codes, field names/types, empty/missing inputs, source attribution,
confidence fields, and the pages stored by `/generate`).

`scripts/check_sentinel_api.py` creates a small temporary git repository
(11 commits on `development`, one unmerged branch, `src/main.rs` with four
lines), starts `forge serve` there with the mock provider, and verifies all
four sentinel endpoints (status codes, field names/types, unavailable states,
git metrics, recent commits, scan health, and the asynchronously stored
analyst insight).

`scripts/check_sensei_api.py` starts `forge serve` for sensei with the mock
provider in a temporary `HOME` and working directory, then verifies all eleven JSON
endpoints and two webhooks (status codes, JSON field names/types, validation
errors, honest confidence/unavailable wording, external mastery updates,
batch/self assessment, and asynchronous knowledge storage). The three API checks
import the shared startup and JSON assertion helpers from `scripts/api_check.py`
(standard library only). The CI workflow runs all three after the example
validator.

`scripts/validate.py`:

- Rejects manifest fields it does not know (including the retired `pending`),
  duplicate case names, and invalid `check`/`run` values. Field types are not
  validated separately; a wrong type may simply raise. Every `.forge` file git
  reports (tracked or new, excluding ignored files) must be listed in a case's
  `paths` or in a manifest's `[build]` entry/sources; otherwise the validator
  fails and names the unlisted file.
- Runs each `forge` invocation with a sanitized environment: a fresh empty
  `HOME`, `TMPDIR` inside the validator's temporary directory, `PATH=/usr/bin:/bin`,
  and only `FORGE_CONFIG` / `FORGE_MOCK=1` when the case asks for them. Inherited
  provider, API-key, and user configuration variables are not passed through.
  Mock runs use a per-case working directory so runtime state does not leak
  between cases or into the checkout.
- Uses `forge check --json` and evaluates the exit code, `status`, and
  diagnostics independently for each invocation (exit codes outside 0, 1, and
  2 or unknown statuses are reported). `check = "ok"` rejects errors and runtime
  failures and allows warnings for check-only cases (counted and reported). A
  mock-runnable case must be warning-free before it is run. `check = "error"`
  requires error diagnostics and every `expect` entry to match a reported
  diagnostic code or message.
- Runs `run = "mock"` cases with `FORGE_MOCK=1 forge run --json` and `run = "test"`
  cases with `forge test --json` (no `FORGE_MOCK`, no provider config; `fixtures`
  passes `--fixtures`), and compares the joined `data.output` lines with
  `expected/<name>.txt` (trailing newlines are ignored). `run_error` expects a
  runtime failure containing the given text instead; the `command_timeout` case
  uses this with an empty expected file. `run = "live_only"` cases still go
  through the same check; when it passes the run is skipped, the case is
  printed as passed with `run skipped: live_only`, and the summary counts it as
  passed (the `skipped` count stays 0).
- Runs `build = true` cases with `forge build --dry-run --json` and checks the
  exit code, status, and detected program kind (`Executable`, `Server`,
  `AgentCli`). The build cases cover all three kinds, including manifest-based
  projects. Compiling one generated program takes about 70 seconds and
  generated target artifacts are not reused between programs, so compiling
  every build case would take more than two minutes per validation run; the
  validator therefore validates the generated project without compiling it. To
  produce a binary, run `forge build <file-or-manifest>` manually.

### `validation.toml` fields

| Field | Meaning |
| --- | --- |
| `name` | Required, unique case name. Expected run output is `expected/<name>.txt`. |
| `paths` | Required, non-empty list of `.forge` files in the case. |
| `check` | `"ok"` (no errors allowed) or `"error"` (errors required; see `expect`). |
| `expect` | For `check = "error"`, strings that must each match a diagnostic code exactly or appear in a diagnostic message. |
| `merge` | `true` composes `paths` into one check; otherwise files are checked one by one. |
| `manifest` | `forge.project.toml` passed to `forge check`, `run`, and `build`; also contributes its `[build]` entry/sources to coverage. |
| `config` | Path passed as `FORGE_CONFIG` for check/run/test/build. |
| `run` | `"mock"`, `"test"`, `"live_only"`, or omitted for check-only cases. |
| `fixtures` | For `run = "test"`, path passed as `--fixtures`. |
| `run_error` | For `run = "mock"` or `run = "test"`, a substring the expected runtime error must contain. |
| `build` | `true` runs `forge build --dry-run --json` for the case. |
| `reason` | Why a case is check-only (or a note when it is also a build case). |

## Web showcase status

The `wiki`, `observer`, `sentinel`, and `forge-sensei` showcases use the v0.3
architecture instead of the removed `Html`/`markdown.render`/static-serving
stack ([ncmlabs/forge#485](https://github.com/ncmlabs/forge/issues/485)):
`wiki`, `sentinel`, and `forge-sensei` expose typed JSON endpoints and serve
their dependency-free static front ends separately (each has a mock-run logic
case and an API smoke test); `observer` is a standalone static SPA that consumes
the runtime's existing introspection endpoints. `wiki` and `forge-sensei` share
the safe Markdown renderer in `shared/markdown.js`. See their READMEs for run
instructions and port notes.

## Known limitations

- There are no known-broken showcases. The wiki no longer includes its old
  untyped semantic-search demo endpoints or server-side HTML routes, the
  sentinel no longer includes its old HTML pages, duplicated observer assets,
  or untyped `api_health` and `api_commits` endpoints, and forge-sensei no
  longer ships its old HTML helpers, single-file workflow, or cron/assess
  scripts. forge-sensei's HTTP API accepts ingestion and session learning
  asynchronously, sets mastery only from client-provided values, does not spawn
  specialists over HTTP, and defaults to the mock provider.
- Generated Rust projects are validated and kind-checked with
  `forge build --dry-run`, not compiled, for the timing reason above.
- Mock runs validate output only; cases that need real Slack/GitHub adapters,
  network access, external agents, or persistent storage are checked but not
  run in the required validation.
