# FORGE guarantees

Five pairs of small programs that show what FORGE checks or enforces. Each pair
shows a mistake and a right version; the mistake fails `forge check` with the
named code (except `supervision`, where the checker has no fitting error, and
`recorded-tests`, where `forge test` rejects a changed prompt).
Outputs below are copied from `forge check`, `forge run`, and `forge test` runs.

## uncertainty

Mistake: the model reply is returned as a fact; `forge check guarantees/uncertainty/wrong.forge` prints:
```text
[E020] Error: unhandled uncertain: `answer` may be uncertain and must be dispatched with when/match
```
Right: `guarantees/uncertainty/main.forge` binds the answer and handles `sure`, `unsure`, `unreliable`, and `else`; the mock run prints `mock response`.
Not guaranteed: `sure` is a confidence level (the mock provider returns 0.85), not truth; the check verifies the dispatch, not the answer.
