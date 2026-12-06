# connectors

A connector is how a surface meets a box: it speaks the surface's protocol on one side and the
box's own agent on the other. The contract is small on purpose (ADR-075):

- code, a service template and a README per surface, under `connectors/<surface>/`;
- one command: `pantheon connector <surface> <box>`;
- the connector calls the box's agent and nothing else — no verdict, no policy, no second opinion
  about the project. The gates live in the harness, and a connector that could disagree with them
  would be a second gate.

## In this repository

`connectors/dsh_claude` — the window's second door, to the box's Claude agents (ADR-096): no
pass-through, no key, two model names per box. See its README.

## What is not in this repository

`connectors/dsh_hermes` — the bridge for the owner's own DeepSeek Harness window — is a personal
surface, not part of the public project: it carries a local service unit and paths that only exist
on one machine. It is kept out of git (`.gitignore`) and lives in the owner's own checkout.

The public harness still has the `connector` command and the contract above; a surface written
against it does not need this repository's permission to exist.
