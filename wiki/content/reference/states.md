# states

Lifecycle state machines with checked transitions and runtime conditions.

## Syntax

```forge
states <Name>
  <from> -> <to>
  <from> -> <to> when memory.<field> <op> <value>
  ...
```

## Description

A `states` declaration defines a finite state machine. Agents bind to a lifecycle via `lifecycle: <StatesName>`, and the compiler checks that only declared transitions are allowed and that every transition condition reads declared `memory.<field>` values. Conditions are evaluated at runtime when `transition to` executes, using the memory at that moment; a condition that is false or not sure fails the handler and leaves the state unchanged.

## Example

```forge
states PageLifecycle
  draft -> review when memory.content_complete
  review -> published when memory.approved
  review -> draft when memory.needs_revision
  published -> archived when memory.archive_requested
  archived -> draft when memory.restore_requested

agent content_manager
  lifecycle: PageLifecycle
  memory
    content_complete: Bool
    approved: Bool
    needs_revision: Bool
    archive_requested: Bool
    restore_requested: Bool

  on submit_for_review
    memory.content_complete = true
    transition to review
```

## Transitioning

Inside an agent handler, use `transition to`:

```forge
states PageLifecycle
  draft -> review when memory.content_complete
  review -> published when memory.approved
  published -> archived when memory.archive_requested

agent content_manager
  lifecycle: PageLifecycle
  memory
    content_complete: Bool
    approved: Bool
    archive_requested: Bool

  on publish_page(slug: Text)
    requires lifecycle == review on fail: give "must be in review"
    memory.approved = true
    transition to published
    give "Published: {slug}"
```

## Key Properties

- The initial state is the first `from` state in the first transition
- The compiler rejects transitions not declared in the `states` block and checks transition conditions
- A transition condition sees only `memory.<field>`; handler parameters, locals, `lifecycle`, and state names are not visible
- Conditions run on `transition to`: the first true or unconditional matching edge permits, and a false or non-sure condition fails the handler with the state unchanged
- `requires lifecycle == <state>` guards ensure correct preconditions
- State machines are stored per-agent instance
- Persistent agents restore their lifecycle state from storage on restart

## See Also

- [agent](/docs?slug=agent) — agents that use lifecycle state machines
- [requires](/docs?slug=requires) — precondition guards for transitions
- [warden](/docs?slug=warden) — supervision reacts to agent state
