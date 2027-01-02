# FORGE guarantees

Five pairs of small programs that show what FORGE checks or enforces. Each pair
shows a mistake and a right version; the mistake fails `forge check` with the
named code (except `supervision`, where `forge check` only warns, and
`recorded-tests`, where `forge test` rejects a changed prompt).
Outputs below are copied from `forge check`, `forge run`, and `forge test` runs.

## uncertainty

Mistake: the model reply is returned as a fact; `forge check guarantees/uncertainty/wrong.forge` prints:
```text
[E020] Error: unhandled uncertain: `answer` may be uncertain and must be dispatched with when/match
```
Right: `guarantees/uncertainty/main.forge` binds the answer and handles `sure`, `unsure`, `unreliable`, and `else`; the mock run prints `mock response`.
Not guaranteed: `sure` is a confidence level (the mock provider returns 0.85), not truth; the check verifies the dispatch, not the answer.

## boundary

Mistake: the pure refund calculation calls the model; `forge check guarantees/boundary/wrong.forge` prints:
```text
[E030] Error: pure function `refund_total` cannot use `reason`
```
Right: `guarantees/boundary/main.forge` has the model read the note and the pure function compute the refund; the mock run prints `reason: mock response` and `refund: 118.8`.
Not guaranteed: that the arithmetic matches your business rules; `pure` only prevents model calls inside the calculation.

## checked-commands

Mistake: a model judges the command output before the exit status is checked; `forge check guarantees/checked-commands/wrong.forge` prints:
```text
[E150] Error: command result 'result' (line 9, column 14) used before checking 'result.success'
```
Right: `guarantees/checked-commands/main.forge` branches on `result.success`; the mock run prints `checks failed: 1 of 12 checks failed`.
Not guaranteed: that the command ran the right checks; the exit status only says whether it succeeded.

## supervision

Mistake: a failing agent with no limit restarts forever; `forge check` warns with `W091` about a warden that restarts with no retry cap or escalation step. A server may want that, so it is no error and there is no `wrong.forge`.
Right: `guarantees/supervision/main.forge` has the warden restart the worker and escalate after 2 crashes; the mock run prints:
```text
restarted worker attempt 2
gave up on worker after 2 failures
```
Not guaranteed: that the warden repairs the job; escalation removes the worker from supervision and the run exits 0.

## recorded-tests

Mistake: a changed prompt is replayed against the committed recording; `forge test --json guarantees/recorded-tests/changed.forge --fixtures guarantees/recorded-tests/main.forge.fixtures.json` exits 1:
```text
LLM error: no recorded response for provider 'mock' (prompt starts: "Summarize this incident update in two sentences: Checkout la"); re-record with: forge run <program.forge> --record guarantees/recorded-tests/main.forge.fixtures.json
```
Right: `guarantees/recorded-tests/main.forge` replays with `forge test` with no `FORGE_MOCK` or config; the committed mock-provider recording prints `mock response` with `0 tok · $0.000`.
Not guaranteed: a recording shows nothing about a new model or a changed prompt; a changed prompt fails instead of calling a model.
