# Roadmap

FORGE's current milestone is **v0.3 — Agent-Native FORGE**: make the language
learnable in one page and exactly machine-readable through the CLI contract, so
an agent can author it without a human translating.

## Where FORGE is today

- **v0.2.0** shipped the language core, compiler, runtime, HTTP server,
  persistent storage, and confidence-tracked orchestration.
- **v0.3** is in progress on the development line. The core keeps only
  orchestration semantics; apps own delivery surfaces such as web UIs, static
  assets, and Markdown rendering.
- The `Html` type, `{!expr}` raw interpolation, `markdown.render`,
  `[server.static]`, and `--watch` hot reload were removed in v0.3. Endpoints
  return typed data, and static front ends are served separately.
- The language has no fixed primitive count; the [reference](/docs?slug=task)
  in this wiki documents the language surface that currently exists.

## Current milestone: v0.3 — Agent-Native FORGE

- one-page language card and `llms.txt` / `forge-card.md`
- a stable JSON envelope and semantic exit codes for every CLI command
- structured diagnostics with stable codes and `forge explain`
- schema and help introspection (`forge schema`, `forge help --json`)
- static dry-run planning (`forge run --dry-run`)
- record/replay tests (`forge run --record`, `forge test`)
- the LLM authoring benchmark measuring pass@1 and pass@3-repair

## What you can build today

- Standalone agent CLIs from a single `.forge` file
- Multi-agent systems with shared event buses
- Knowledge-driven agents that learn from interactions
- HTTP servers with typed JSON endpoints and webhooks
- Provider-independent code (swap the LLM provider via config)
- Supervised agents with wardens, typed events, and confidence handling

## Tracks

- **Lean core** — keep language and orchestration semantics in core; delivery
  surfaces live in apps and examples such as this wiki.
- **CLI contract** — make every command machine-readable and predictable.
- **Authorability** — docs, scaffolding, and skills so agents write FORGE
  correctly from one page.
- **Proof** — measure authoring quality with the benchmark.

See the FORGE repository roadmap for issue-level status.
