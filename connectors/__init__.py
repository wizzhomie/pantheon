"""Connectors: one surface on one side, the box's own agent on the other.

A connector is how somebody else's chat window meets a box. It is not a model and not a copy of the
agent: the window asks for a model name, the connector answers for that name by running a real Hermes
session in the box, and everything else it does not understand is passed through untouched to the
provider the window was already using.

Each surface has its own folder because each surface speaks its own protocol and its own settings:

* ``dsh_hermes`` — the DeepSeek Harness window talking to a box's Hermes profiles;
* (next) a Claude Code connector would be a different protocol and a different folder, not a variant of
  this one.

The contract every connector keeps:

1. **One directory per surface.** Code, a unit template and a README that says how to wire that surface.
2. **The box stays the agent.** The connector never answers from a model of its own: it runs the box's
   Hermes, in a named profile and session, and returns what the agent said.
3. **Pass-through is the default.** Anything not claimed by the connector goes to the upstream provider
   byte for byte, so an unrelated conversation in the same window keeps working.
4. **The key is never read.** Credentials stay the window's business, or the box's.
5. **Tests without a network.** The routing and protocol shaping are pure functions; a test never needs
   a model, a container or a port.
"""
