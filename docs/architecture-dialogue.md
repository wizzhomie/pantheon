# The architecture conversation: the frame

This is a frame for a conversation with the architect — not a document about a particular project's
architecture. Its task is to ensure that every meeting ends not with an opinion but with an accepted and
recorded decision that will outlive the session.

## Who and where

**The owner** decides and accepts. **The architect** is a permanent channel, not a call: its own session,
its own memory, its own home in the box (`cella/profiles/aurelius/`). It reads everything it needs —
code, tests, git history, documentation, the decision register, records, the database — and writes
nothing: no code, no project files, no push. Secrets (`.env`, tokens, keys) are closed even to reading
(D88/ADR-088). The boundary of the project and records is held by a read-only mount, the rest — by the
guard and its log `hooks/denied.jsonl`.

**The orchestrator** (this session) carries facts and transfers what is accepted into the project. The
architect does not edit the project and does not run tasks — that is Augustus, the gates and the checks.

## Three things that are not confused

1. **Facts** — given by code: units, who imports whom, cycles, the boundary verdict. They are not
   discussed but read: `pantheon arch <box> --facts` puts a snapshot into the architect's home
   (`ARCHITECTURE-FACTS.md`). A snapshot is not a decision; it says "as it is".
2. **Conversation** — what we build, what hurts, what we want, what we will pay. Options and prices live
   here.
3. **Decision** — a verifiable rule plus a reason, accepted by the owner and recorded. The decision
   moves into the project: `.pantheon/architecture.md` (conversation and intentions) and
   `.pantheon/architecture.toml` (machine rules) plus an ADR record with the hash of what was accepted.

## Order of the conversation

Five questions, always in this order. One question — one answer, options with a price.

1. **Where we are.** What exists by facts: units, dependencies, cycles, what is already checked by code.
2. **What hurts.** Which changes are expensive, what breaks most often, where boundaries hold only by
   agreement.
3. **What we want.** Three to five tiered rules: who may do what to whom, what is forbidden forever.
4. **What we will pay.** What will have to be fixed (in which modules, how many places), and what to
   accept as is — with a reason and a date.
5. **What we fix.** Which rules go into the check model now, which remain an intention in the document.

Rules of the conversation itself:

- the architect neither praises nor scolds the code: it names the hole and what to close it with;
- no "we need clean architecture": only a verifiable rule;
- every option — with a price and with what will break if we do not do it;
- "I don't know" is an acceptable answer; a hole in the facts is a reason for a snapshot or reading, not
  a hypothesis.

## What remains after the conversation

| artifact | where | who writes |
|---|---|---|
| `ARCHITECTURE-FACTS.md` | architect's home | code (`arch --facts`) |
| `ARCHITECTURE.md` | architect's home | architect |
| `.pantheon/architecture.md` | project | orchestrator after "accepted" |
| `.pantheon/architecture.toml` | project | orchestrator after "accepted" |
| decision record + hashes | decision register and handoff | orchestrator |
| `hooks/denied.jsonl` | architect's home | guard (what the role tried to do) |

## Acceptance

1. The architect ends the conversation with a memorandum in its home: what we decided, why, what we
   postponed.
2. The owner says "accepted" (or "accepted, except item N").
3. The orchestrator transfers what is accepted: the machine part — to `.pantheon/architecture.toml`, the
   text — to `.pantheon/architecture.md`, puts a decision record with the date and the hash of the
   memorandum.
4. `pantheon arch <box>` runs the boundaries against the new model; violations — into the next
   conversation, not into silence.

The unaccepted remains a draft marked "not accepted" with a date — it is visible and does not pass itself
off as a decision.

## Drift and revision

- The snapshot is updated at the owner's word or before every meeting; after — necessarily.
- A boundary verdict that changed without a decision is a topic for the next conversation, not a reason
  to fix the model silently.
- Revision triggers: a new milestone, a shift in the project's goal, the third case when a rule from the
  model hinders work, or when boundaries hold only by agreement.

## What the frame does not do

- It does not replace the check: `arch` checks only what is written in the model (imports and
  boundaries), while behavior, the database schema and the quality of decisions remain with tests and
  ADRs.
- It does not force the architect to agree: its refusal is just as much a result of the conversation.
- It does not consider the conversation free: every answer of the role is a paid call (usually fractions
  of a cent), the snapshot and the check — 0 ¢.
