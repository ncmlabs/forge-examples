#!/usr/bin/env bash
# sensei-e2e-test.sh — Self-contained end-to-end test against the mock provider.
# Starts `forge serve` in a temporary HOME/cwd, checks the JSON API, webhooks,
# the CLI client, and asynchronous knowledge storage.
#
# Usage: FORGE=/path/to/forge bash forge-sensei/scripts/sensei-e2e-test.sh
set -euo pipefail

SENSEI_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO_ROOT="$(cd "$SENSEI_ROOT/.." && pwd)"
FORGE="${FORGE:-forge}"
SENSEI_BIN="${SENSEI_BIN:-$SENSEI_ROOT/bin/forge-sensei}"
PASSED=0
FAILED=0
WORK=""

cleanup() {
  if [ -n "${SPID:-}" ]; then
    kill "$SPID" 2>/dev/null || true
    wait "$SPID" 2>/dev/null || true
  fi
  if [ -n "$WORK" ] && [ -d "$WORK" ]; then
    rm -rf -- "$WORK"
  fi
}
trap cleanup EXIT

if ! command -v "$FORGE" &>/dev/null; then
  echo "Error: forge binary not found: $FORGE (set FORGE or add forge to PATH)"
  exit 1
fi
if [[ "$FORGE" != /* ]]; then
  FORGE="$PWD/$FORGE"
fi
if ! command -v curl &>/dev/null; then
  echo "Error: curl is required"
  exit 1
fi

if [ ! -x "$SENSEI_BIN" ]; then
  echo "Building forge-sensei client..."
  mkdir -p "$SENSEI_ROOT/bin"
  "$FORGE" build "$SENSEI_ROOT/client" -o "$SENSEI_BIN"
fi

WORK=$(mktemp -d "${TMPDIR:-/tmp}/forge-sensei-e2e.XXXXXX")
mkdir -p "$WORK/home" "$WORK/cwd"
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')
BASE="http://127.0.0.1:$PORT"
FACT="mock response gizmo predict check task greet with needs and gives clause flow pipeline with stages agent bot with start handler pure add function signature warden guard with manages list parse_ok"

( cd "$WORK/cwd" && exec env HOME="$WORK/home" TMPDIR="$WORK/cwd" FORGE_MOCK=1 FORGE_LOG_LEVEL=quiet \
  "$FORGE" serve "$SENSEI_ROOT/server/web.forge" \
  -s "$SENSEI_ROOT/shared/types.forge" \
  -s "$SENSEI_ROOT/shared/events.forge" \
  -s "$SENSEI_ROOT/shared/states.forge" \
  -s "$SENSEI_ROOT/server/tasks.forge" \
  -s "$SENSEI_ROOT/server/flows.forge" \
  -s "$SENSEI_ROOT/server/agent.forge" \
  --host 127.0.0.1 --port "$PORT" ) > "$WORK/serve.log" 2>&1 &
SPID=$!

ready=false
for _ in $(seq 1 100); do
  if curl -s -m 1 "$BASE/api/status" >/dev/null 2>&1; then ready=true; break; fi
  if ! kill -0 "$SPID" 2>/dev/null; then break; fi
  sleep 0.25
done
if [ "$ready" != true ]; then
  echo "Error: server did not become ready"; cat "$WORK/serve.log"; exit 1
fi

CODE=""
BODY=""
request() {
  local method="$1" path="$2"
  shift 2
  CODE=$(curl -sS -m 30 -o "$WORK/body" -w '%{http_code}' -X "$method" "$@" "$BASE$path")
  BODY=$(cat "$WORK/body")
}

pass() { PASSED=$((PASSED + 1)); echo "  PASS: $1"; }
fail() { FAILED=$((FAILED + 1)); echo "  FAIL: $1"; [ -n "${2:-}" ] && echo "    $2"; }

expect() {
  local label="$1" want_code="$2" needle="$3"
  if [ "$CODE" = "$want_code" ] && { [ -z "$needle" ] || grep -Fq -- "$needle" <<<"$BODY"; }; then
    pass "$label"
  else
    fail "$label" "HTTP $CODE body: ${BODY:0:300}"
  fi
}

echo "=== forge-sensei E2E Test (mock provider, $BASE) ==="
echo ""

request GET /api/status
expect "status" 200 '"forge-sensei | Level: novice | Mastery: 0% | Interactions: 0"'

request POST /api/ingest-fact --data-urlencode "category=SYNTAX" --data-urlencode "fact=$FACT"
expect "ingest-fact accepted" 200 'Accepted fact [SYNTAX]'
for _ in $(seq 1 40); do
  grep -Fq 'gizmo predict check' "$WORK/home/.forge/sensei/knowledge.json" 2>/dev/null && break
  sleep 0.25
done
grep -Fq 'gizmo predict check' "$WORK/home/.forge/sensei/knowledge.json" 2>/dev/null \
  && pass "fact stored asynchronously" || fail "fact stored asynchronously"

request POST /api/ingest-fact --data-urlencode "category=" --data-urlencode "fact=x"
expect "ingest-fact rejects missing category" 400 'category and fact are required'

request POST /api/ask --data-urlencode "question=What is & + % FORGE?"
expect "ask form encoding" 200 '"confidence_tier":"sure"'
request POST /api/ask --data-urlencode "question="
expect "ask rejects empty question" 400 '"confidence_tier":"unknown"'

request POST /api/review --data-urlencode $'code=pure bad\n  do\n    give 1'
expect "review" 200 '"result":"mock response"'
request POST /api/review --data-urlencode "code="
expect "review rejects empty code" 400 'No code was provided to review.'

request POST /api/ingest --data-urlencode "document_path="
expect "ingest rejects empty path" 400 'A document path is required.'

request GET "/api/assess-detailed?test_input=gizmo%20predict%20check&expected=mock%20response"
expect "assess-detailed made" 200 '"passed":true'
grep -Fq '"confidence_tier":"sure"' <<<"$BODY" && pass "assess-detailed confidence tier" || fail "assess-detailed confidence tier"
request GET "/api/assess-detailed?test_input=&expected=x"
expect "assess-detailed rejects empty input" 400 '"status":"invalid"'

request POST /api/self-assess -H 'Content-Type: application/json' -d '{}'
expect "self-assess made" 200 'Self-assessment complete: 0/5 assessments passed (0%); 0 not assessed, level novice.'

request POST /api/batch-assess -H 'Content-Type: application/json' \
  -d '{"tests":["gizmo predict check","gizmo"],"expectations":["mock response","mock response"]}'
expect "batch-assess made" 200 '2/2 assessments passed (100%); 0 not assessed'
request POST /api/batch-assess -H 'Content-Type: application/json' \
  -d '{"tests":["a"],"expectations":[]}'
expect "batch-assess rejects mismatched arrays" 400 '"status":"invalid"'

request POST /api/learn-from-session --data-urlencode "question=How?" --data-urlencode "resolution=Do it"
expect "learn-from-session" 200 'Accepted session lesson (confidence: sure)'
request POST /api/learn-from-session --data-urlencode "question=" --data-urlencode "resolution=x"
expect "learn-from-session rejects empty input" 400 'question and resolution are required'

request POST /api/update-mastery --data-urlencode "score=55"
expect "update-mastery external value" 200 'Mastery set to apprentice (55%)'
request POST /api/update-mastery --data-urlencode "score=101"
expect "update-mastery rejects >100" 400 'between 0 and 100'
request POST /api/update-mastery --data-urlencode "score=-1"
expect "update-mastery rejects <0" 400 'between 0 and 100'
request GET /api/status
expect "status reflects external mastery" 200 'Level: apprentice | Mastery: 55%'

request POST /api/deep-dive --data-urlencode "topic=SYNTAX"
expect "deep-dive honest about HTTP" 200 'No specialist was spawned for [SYNTAX]'
request POST /api/deep-dive --data-urlencode "topic="
expect "deep-dive rejects empty topic" 400 'A topic is required.'

request POST /webhook/webhook_ingest -H 'Content-Type: application/json' \
  -d '{"category":"SYNTAX","fact":"webhook fact"}'
expect "webhook ingest" 200 'accepted: fact queued for learning'
request POST /webhook/webhook_learn -H 'Content-Type: application/json' \
  -d '{"question":"q","resolution":"r"}'
expect "webhook learn" 200 'accepted: session lesson queued for learning (confidence: sure)'
request POST /webhook/webhook_ingest -d 'x=1'
expect "webhook requires JSON content type" 400 'Content-Type must be application/json'

echo ""
echo "--- CLI client ---"
export FORGE_SENSEI_SERVER="$BASE"
OUT=$(FORGE_SENSEI_SERVER="$BASE" "$SENSEI_BIN" status 2>&1 || true)
grep -Fq 'forge-sensei | Level:' <<<"$OUT" && pass "client status" || fail "client status" "$OUT"
OUT=$(FORGE_SENSEI_SERVER="$BASE" "$SENSEI_BIN" query 'What is & + % FORGE?' 2>&1 || true)
grep -Fq '"confidence_tier":"sure"' <<<"$OUT" && pass "client query encodes special characters" || fail "client query encodes special characters" "$OUT"
OUT=$(FORGE_SENSEI_SERVER="$BASE" "$SENSEI_BIN" review $'pure bad\n  do\n    give 1' 2>&1 || true)
grep -Fq '"result":"mock response"' <<<"$OUT" && pass "client review" || fail "client review" "$OUT"
OUT=$(FORGE_SENSEI_SERVER="$BASE" "$SENSEI_BIN" ingest-fact TEST "smoke client fact" 2>&1 || true)
grep -Fq 'Accepted fact [TEST]' <<<"$OUT" && pass "client ingest-fact" || fail "client ingest-fact" "$OUT"
OUT=$(FORGE_SENSEI_SERVER="$BASE" "$SENSEI_BIN" ingest "$REPO_ROOT/README.md" 2>&1 || true)
grep -Fq 'Accepted ingest request:' <<<"$OUT" && pass "client ingest" || fail "client ingest" "$OUT"

echo ""
echo "=== Results: $PASSED passed, $FAILED failed ==="
[ "$FAILED" -eq 0 ]
