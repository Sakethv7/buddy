# Buddy Concepts

Buddy is useful when it behaves like a compact state estimator, not a roleplay shell with random “context.”

## Core Model

Buddy has four durable context layers:

```mermaid
flowchart TD
    A["Live User Prompt"] --> B["Routing Layer"]
    B --> C["Durable Memory<br/>buddy_memory.md + identity.md"]
    B --> D["Short-Horizon Awareness<br/>journal + Jarvis"]
    B --> E["Task-State Evidence<br/>OneNote open loops"]
    B --> F["Knowledge Retrieval<br/>vault + docs + web"]
    C --> G["Prompt Assembly"]
    D --> G
    E --> G
    F --> G
    G --> H["Model Response"]
```

The stack should stay asymmetric.
Memory stores stable identity and recurring context.
Awareness stores recent behavioral pattern.
OneNote stores unresolved operational loops.
Retrieval stores factual support.

If Buddy blurs those layers, it starts sounding aware while actually hallucinating state.

## OneNote Open-Loop Rule

Buddy should trust structure before semantics.

The intended convention is:

- A normal left-aligned line is a main task or question.
- A bold indented line under it is an answer or status block.
- No following status block means the item is open.
- Explicit closure words like `done`, `completed`, `sent`, or `resolved` close the loop.
- Explicit continuation words like `continued`, `open`, `follow up`, `pending`, or `not done` keep it active.

This is better than keyword search alone because it uses the note layout as the data model.

## Memory Evolution

Buddy should not promote raw chat fragments into durable memory just because they sound important.

Promotion should prefer:

- stable identity
- recurring project constraints
- durable preferences
- active strategic threads

Promotion should avoid:

- temporary moods
- one-off todos
- restatements of the current prompt
- fake summaries of work not yet verified

## Auth Philosophy

OneNote auth should disappear from the user’s mental loop.

The right shape is:

```mermaid
sequenceDiagram
    participant U as User
    participant B as Buddy
    participant MS as Microsoft Graph
    U->>B: buddy
    B->>B: check cached token + cooldown
    alt token valid
        B->>MS: sync allowlisted notebooks
    else token refreshable
        B->>MS: refresh token
        B->>MS: sync allowlisted notebooks
    else no token
        B-->>U: ask for device auth once
    end
```

If auth requires repeated manual handling, the feature is not finished.

## Product Bar

The next useful Buddy features should improve one of three things:

1. state estimation
2. action prioritization
3. memory quality

If a feature only increases apparent personality or passive chatter, it is probably noise.
