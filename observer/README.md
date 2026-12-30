# FORGE Observer

Standalone runtime inspector that connects to any running FORGE server. Like
Erlang's `:observer`, but purpose-built for FORGE concepts: wardens,
confidence, token economy, stuck detection, and knowledge stores.

The Observer is a static single-page app. It has no FORGE server, no
`forge.config.toml`, and makes no LLM calls — it reads the target server's
`/__forge/*` introspection endpoints and SSE trace stream directly from the
browser.

## Quick start

Start a FORGE server to observe, for example the wiki:

```bash
# Terminal 1 — target server (mock provider, default port 3000)
FORGE_MOCK=1 forge serve wiki/server.forge -s wiki/shared.forge

# Terminal 2 — serve the Observer's static files
python3 -m http.server 8000 --directory observer/static

# Open in browser
open 'http://127.0.0.1:8000/?server=http://127.0.0.1:3000'
```

Click **Connect** or pass `?server=<url>` to connect immediately; the URL is
also remembered in `localStorage`. The input defaults to
`http://localhost:3000`. The Observer's own static server can be any static
file server — it only needs to serve `observer/static/`.

The page loads DaisyUI, Tailwind CSS, and D3 from public CDNs; D3 powers
Topology and Timeline.

## Views

### Tree

Supervision hierarchy: system root, wardens, and managed agents. Click any
node to inspect memory fields, timers, stuck/hallucination flags, event counts,
and lifecycle state. The shared SSE event log shows runtime activity live.

### Topology

D3 force-directed graph of agent composition wiring and warden supervision.
Nodes pulse on events; click a node for details. Bindings come from the
server's declared `system` topology, including agents that are currently
inactive.

### Cockpit

Orchestration view for a running clone-dev / dev-cycle swarm: pipeline stages,
pending human decisions, and per-agent state pills. Falls back to an empty
state when the target has no clone-dev agents.

### Task DAG

Renders the clone-dev mastermind's `task_graph` memory as a DAG. It refreshes
when graph events arrive over SSE and polls as a fallback. Empty until a
`/clone_dev` workflow seeds tasks.

### Costs

Live token economy from `/__forge/inspect/costs` plus `llm_response` SSE
frames: call counts, input/output tokens, USD cost, per-operation / per-agent /
per-provider tables, confidence histogram, schedule/phase attribution, and
budget/concurrency skip tallies.

### Mastery

Per-(specialist, project) mastery levels and the
`approval_asks_per_task` trend from `/__forge/inspect/mastery`. Refetches on
`event_emit` frames whose `event_name` is `TaskCompleted` or `MasteryUpdated`.

### Schedules

Live schedule/wake surface from `/__forge/inspect/schedules` with a one-second
countdown per next run, status badges, and declared webhook rows. Refreshes on
`schedule_*`, `webhook_received`, and `correlation_*` SSE frames.

### Timeline

D3 swim-lane timeline of buffered SSE events with category filters, brush
zoom, double-click reset, and click-to-inspect. Clicking a tick shows the event
type, category, wall-clock time, summary, and raw payload below the chart.

### Live data caveat

Agents that declare no `subscribe` handlers exit right after startup
(`AgentShutdown reason channel_closed`), so a demo server such as the wiki shows
only its reactive `search_agent` as running. The Topology view still shows the
declared wiring for all agents, and agents re-appear when their events are
active.

## Server endpoints used

- `GET /__forge/inspect/topology` — system graph and wiring
- `GET /__forge/inspect/agents` — running instances
- `GET /__forge/inspect/agents/:id` — deep agent state
- `GET /__forge/inspect/wardens` — supervision health
- `GET /__forge/inspect/costs` — token economy
- `GET /__forge/inspect/mastery` — mastery and task records
- `GET /__forge/inspect/schedules` — schedules, correlations, webhooks
- `GET /__forge/inspect/storage` — storage stats
- `GET /__forge/events` — SSE live trace stream
- `POST /__forge/inject/:type` — failure injection (testing)

## Files

```
observer/
  README.md                This file
  static/
    index.html             SPA shell and tab markup
    css/observer.css       Layout, timeline, tree, and detail styles
    js/api.js              Fetch/SSE client and formatting helpers
    js/events.js           SSE trace labels, buffer, and event log
    js/observer.js         Connection lifecycle and tab controller
    js/tree.js             Supervision tree view
    js/detail.js           Shared agent/warden/system detail panel
    js/topology.js         D3 topology graph
    js/cockpit.js          Pipeline, decisions, and agent activity
    js/taskdag.js          Task graph view
    js/costs.js            Token economy dashboard
    js/mastery.js          Mastery progression view
    js/schedules.js        Schedule and webhook view
    js/timeline.js         D3 trace timeline
```
