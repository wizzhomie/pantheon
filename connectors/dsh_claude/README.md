# dsh_claude — the DSH window's second door: the box's Claude agents

ADR-096, point 6. Next to `dsh_hermes`, on its own port, under its own model names:
`claude-orchestrator` and `claude-architect`. Each is a role the box declares with
`adapter = "claude"` in `persona/agents.toml`; the turn is `harness.agents.ask`, which runs
`claude -p --resume` as the agent's own OS user on the owner's subscription.

Unlike the Hermes door, nothing passes through: there is no provider behind this port, and no
key reaches it. A model name the box does not declare is a 404.

## How to enable

1. Service (template: `pantheon-claude-bridge.service`):
   `python3 -m harness connector dsh-claude <box> --port 8789`, run from a checkout that has
   `harness/agents.py`, as the user the sudo rule of `deploy/agent-user.sh create` names.
2. In the window, a separate provider whose `baseURL` is `http://127.0.0.1:8789` (a prefix such
   as `/anthropic` also works), with two models, `claude-orchestrator` and `claude-architect`.
   Its key may be any non-empty text: the connector does not read it.

## What the window sees

- The answer streams as the agent writes it; a comment line every 15 s keeps a silent turn alive.
- A role still answering says "Ещё отвечаю на предыдущее сообщение" at once: one session never
  runs two turns.
- The window's compaction request is answered without a model: the agent's memory is its own
  session and `handoff.md`, not the window's history.
- The person's last phrase is what the agent gets; the rest of the window's history is not sent.

## Check

```
curl -s http://127.0.0.1:8789/v1/models          # the two names this box declares
curl -sN -m 600 http://127.0.0.1:8789/v1/messages -H 'content-type: application/json' \
  -d '{"model":"claude-architect","stream":true,"max_tokens":512,
       "messages":[{"role":"user","content":"who are you in one sentence?"}]}'
```
