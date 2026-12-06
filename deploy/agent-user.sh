#!/usr/bin/env bash
# The agents' own OS user (ADR-096): create it, and prove it is a boundary and a subscription route.
#
#   deploy/agent-user.sh check            read-only: what is there, what is missing
#   deploy/agent-user.sh create           create the user, its homes and the one sudo rule
#   deploy/agent-user.sh probe            two `claude -p` calls as the agent, and the leak checks
#
# `check` and `probe` change nothing except the agent's own session files. `create` needs sudo
# and prints every command before it runs it. `create` and `probe` run as the owner with the
# ordinary sudo he already has; the one rule `create` writes is what the bridge will need at
# run time: the owner may run `claude`, and nothing else, as the agent. Login of the agent user is the owner's act and is
# not scripted: see the note printed by `create`.
set -euo pipefail

AGENT="${PANTHEON_AGENT_USER:-pantheon-agent}"
OWNER="${PANTHEON_OWNER_USER:-ubuntu}"
BOX="${PANTHEON_BOX:-docflow}"
CLAUDE_BIN="${PANTHEON_CLAUDE:-$(command -v claude || true)}"
ROLES=(orchestrator architect)

say()  { printf '%s\n' "$*"; }
ok()   { printf 'PASS  %s\n' "$*"; }
bad()  { printf 'FAIL  %s\n' "$*"; FAILED=1; }
note() { printf '      %s\n' "$*"; }
run()  { printf '+ %s\n' "$*"; "$@"; }
FAILED=0

check() {
  say "== check (read-only)"
  [[ -n "$CLAUDE_BIN" ]] && ok "claude: $CLAUDE_BIN ($("$CLAUDE_BIN" --version 2>&1 | head -1))" || bad "claude is not installed"
  if id "$AGENT" >/dev/null 2>&1; then ok "user $AGENT exists (uid $(id -u "$AGENT"))"; else bad "user $AGENT does not exist"; fi
  for name in ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX; do
    [[ -n "${!name:-}" ]] && bad "$name is set in this shell (names only, value not shown)" || ok "$name is not set here"
  done
  if id "$AGENT" >/dev/null 2>&1; then
    for role in "${ROLES[@]}"; do
      [[ -d "/home/$AGENT/agents/$BOX/$role" ]] && ok "home for $role exists" || bad "home for $role is missing"
    done
    [[ -f "/home/$AGENT/.claude/.credentials.json" ]] && ok "agent login present (path only)" || bad "agent is not logged in yet"
  fi
  [[ -f "/etc/sudoers.d/$AGENT" ]] && ok "sudo rule present" || bad "sudo rule missing"
}

create() {
  say "== create (needs sudo; each command is printed first)"
  id "$AGENT" >/dev/null 2>&1 || run sudo useradd --create-home --shell /bin/bash "$AGENT"
  run sudo chmod 750 "/home/$AGENT"
  for role in "${ROLES[@]}"; do
    run sudo -u "$AGENT" mkdir -p "/home/$AGENT/agents/$BOX/$role"
  done
  local rule="$OWNER ALL=($AGENT) NOPASSWD: $CLAUDE_BIN"
  printf '+ write /etc/sudoers.d/%s: %s\n' "$AGENT" "$rule"
  local tmp; tmp="$(mktemp)"; printf '%s\n' "$rule" >"$tmp"
  sudo visudo -cf "$tmp" >/dev/null
  sudo install -m 0440 -o root -g root "$tmp" "/etc/sudoers.d/$AGENT"; rm -f "$tmp"
  say
  say "Next, by the owner (a browser is needed once; the agent user is logged in to the SAME account):"
  say "  sudo -iu $AGENT claude      # then /login and follow the link; exit when it says logged in"
  say "Then: deploy/agent-user.sh check && deploy/agent-user.sh probe"
}

as_agent() { # run claude as the agent with a short environment, like harness/agents.py does
  sudo -n -u "$AGENT" env -i PATH=/usr/bin:/bin HOME="/home/$AGENT" LANG=C.UTF-8 \
    "$CLAUDE_BIN" "$@"
}

probe() {
  say "== probe: two calls as $AGENT on the subscription (a few tokens each)"
  local home="/home/$AGENT/agents/$BOX/orchestrator" out1 out2 sid1 sid2
  out1="$(mktemp)"; out2="$(mktemp)"
  ( cd /tmp && sudo -n -u "$AGENT" env -i PATH=/usr/bin:/bin HOME="/home/$AGENT" LANG=C.UTF-8 \
      bash -c "cd '$home' && '$CLAUDE_BIN' -p 'Reply with exactly the word: pong' \
        --output-format stream-json --verbose --include-partial-messages --permission-prompts none" ) >"$out1" || true
  sid1="$(python3 - "$out1" <<'PY'
import json, sys
for line in open(sys.argv[1]):
    try: e = json.loads(line)
    except ValueError: continue
    if e.get("type") == "result":
        print(e.get("session_id", ""))
PY
)"
  [[ -n "$sid1" ]] && ok "first call answered; session $sid1" || { bad "first call returned no result"; head -c 400 "$out1"; return; }
  ( cd /tmp && sudo -n -u "$AGENT" env -i PATH=/usr/bin:/bin HOME="/home/$AGENT" LANG=C.UTF-8 \
      bash -c "cd '$home' && '$CLAUDE_BIN' -p 'What single word did I ask you to reply with?' --resume '$sid1' \
        --output-format stream-json --verbose --include-partial-messages --permission-prompts none" ) >"$out2" || true
  python3 - "$out1" "$out2" <<'PY'
import json, sys
for label, path in (("first", sys.argv[1]), ("second", sys.argv[2])):
    kinds, result = [], None
    for line in open(path):
        try: e = json.loads(line)
        except ValueError: continue
        kinds.append(e.get("type"))
        if e.get("type") == "result": result = e
    if result is None:
        print(f"      {label}: no result event; event types seen: {sorted(set(map(str, kinds)))}"); continue
    keys = sorted(result)
    print(f"      {label}: result keys = {keys}")
    print(f"      {label}: session_id = {result.get('session_id')}, is_error = {result.get('is_error')}")
    print(f"      {label}: usage = {json.dumps(result.get('usage'))}")
    print(f"      {label}: total_cost_usd = {result.get('total_cost_usd')}  (an estimate on a subscription)")
    print(f"      {label}: text = {str(result.get('result'))[:120]!r}")
    init = [json.loads(l) for l in open(path) if '"subtype": "init"' in l or '"subtype":"init"' in l]
    if init: print(f"      {label}: init keys = {sorted(init[0])}")
PY
  sid2="$(python3 - "$out2" <<'PY'
import json, sys
for line in open(sys.argv[1]):
    try: e = json.loads(line)
    except ValueError: continue
    if e.get("type") == "result": print(e.get("session_id", ""))
PY
)"
  [[ "$sid2" == "$sid1" ]] && ok "the second call continued the same session" || bad "session changed: $sid1 -> $sid2"
  grep -qi "pong" "$out2" && ok "the second call remembered the first" || bad "the second call did not recall 'pong'"
  rm -f "$out1" "$out2"

  say "== leak checks: what the agent user must NOT be able to do"
  local target
  for target in "/home/$OWNER/.ssh" "/home/$OWNER/.claude" "/home/$OWNER/pantheon/castra/$BOX/cella/.env"; do
    if sudo -n -u "$AGENT" test -r "$target" 2>/dev/null; then bad "agent can read $target"; else ok "agent cannot read $target"; fi
  done
  if sudo -n -u "$AGENT" test -w "/home/$OWNER/$BOX" 2>/dev/null; then bad "agent can write the project /home/$OWNER/$BOX"; else ok "agent cannot write the project"; fi
  note "(the agent is allowed to READ the project later, by an ACL: not part of this probe)"
}

case "${1:-check}" in
  check) check ;;
  create) create ;;
  probe) probe ;;
  *) say "usage: $0 check|create|probe"; exit 2 ;;
esac
exit "$FAILED"
