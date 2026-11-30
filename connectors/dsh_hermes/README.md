# dsh_hermes — a DSH window that answers in the box's voice

The first Pantheon connector. DSH (DeepSeek Harness) can give a provider an arbitrary address and show its
model catalog. That is enough: the connector sits on that address, answers for two model names
(`hermes-orchestrator`, `hermes-architect`) with real Hermes sessions in the box, and forwards everything
else to the provider as it is.

Why a separate folder: the box does not know what DSH is. The window speaks Anthropic Messages, Hermes
speaks CLI and its own session store; someone translates, and that someone belongs to the surface. For
Claude Code it will be another protocol and another folder, not a variant of this one.

## How to enable

1. Service (a template nearby): `ExecStart=/usr/bin/python3 -m harness connector dsh <box> --port 8788`,
   `WorkingDirectory` and `PYTHONPATH` — the repository root, `After=docker.service`.
2. In the window's profile, for the provider `llm-deepseek` set `baseURL: http://127.0.0.1:8788` and add to
   the `models` catalog two entries with the ids `hermes-orchestrator` and `hermes-architect`. The window
   picks up the change on the fly. An address with a prefix (`…:8788/anthropic`) also works: the connector
   considers any path that ends in `/v1/messages` its own.
3. In the chat choose the model `Hermes · Orchestrator` or `Hermes · Architect`. The other chats keep going
   to the real API.

## What is inside

- `bridge.target()` — model name → profile and session. Everything not in the table is not ours.
- `bridge.last_user_text()` — the agent gets the person's last phrase, not the whole window history: Hermes
  has its own session and its own memory.
- `bridge.stream_events()` — the answer as a stream of Anthropic Messages events, so the window draws it as
  it arrives.
- `Bridge.pass_through()` — a pass-through proxy: headers and body as they are, the connector neither reads
  nor stores the key.
- `bridge.argv()` — one `docker exec` into the box: `hermes --profile <role> chat -c <session> …`.

## Check

```
curl -s -m 10 http://127.0.0.1:8788/anthropic/v1/models -H 'authorization: Bearer probe' -o /dev/null \
  -w '%{http_code}\n'          # 401 from the real API = the proxy is alive
```

A full round trip (costs Hermes tokens):

```
curl -sN -m 600 http://127.0.0.1:8788/anthropic/v1/messages -H 'content-type: application/json' \
  -d '{"model":"hermes-architect","stream":true,"max_tokens":512,
       "messages":[{"role":"user","content":"who are you in one sentence?"}]}'
```

## A pause before the answer is normal

`hermes-*` is answered not by a model but by a Hermes session in the box: the connector waits for it
entirely and only then returns the text. A pause of 6–15 seconds before the first word is expected, not a
hang.

## Two failures that were already here

1. **404 on `hermes-*`.** The window called `/anthropic/v1/messages`, the connector considered only
   `/v1/messages` its own and sent the request to the provider, where no such model exists. Now a path
   **ending** in `/v1/messages` is considered its own, and `baseURL` can be set both with a prefix and
   without.
2. **`stream ended before message_stop` on `deepseek-*` models.** The connector forwarded
   `accept-encoding` upstream, got gzip and returned compressed bytes, dropping `content-encoding`. Now
   `accept-encoding` does not go upstream, and the body is always returned uncompressed with an explicit
   `content-length`; `forward_headers()` and `reply_headers()` hold this by rules, not by memory.

If it fails again: 404 — look at the path (`POST /v1/messages`), `STREAM_CLOSED` — check whether
`content-encoding` came back; the service log prints the code of every `POST`.

## What the connector does not do

- It does not answer from a model: every "our" name is a real Hermes session and its bill.
- It does not store the key and does not read credentials.
- It does not pretend to be the box: if the agent is not up, the window will get the agent's error, not an
  invented answer.
