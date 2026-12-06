#!/usr/bin/env bash
# The agents' own OS user (ADR-096): create it, and prove it is a boundary and a subscription route.
#
#   deploy/agent-user.sh check            read-only: what is there, what is missing
#   deploy/agent-user.sh create           create the user, its homes and the one sudo rule
#   deploy/agent-user.sh probe            two `claude -p` calls as the agent, and the leak checks
#   deploy/agent-user.sh guard            install the lock script where the agent can read it and not write it
#   deploy/agent-user.sh trim             five one-word calls: what each switch takes off the fixed cost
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

for value in "$AGENT" "$OWNER" "$BOX"; do
  [[ "$value" =~ ^[a-z_][a-z0-9_-]*$ ]] || { echo "refusing a name that is not a plain identifier: $value" >&2; exit 2; }
done
STATE="${PANTHEON_AGENT_STATE:-/home/$OWNER/.pantheon-agents/$BOX}"

check() {
  say "== check (read-only)"
  [[ -n "$CLAUDE_BIN" ]] && ok "claude: $CLAUDE_BIN ($("$CLAUDE_BIN" --version 2>&1 | head -1))" || bad "claude is not installed"
  if id "$AGENT" >/dev/null 2>&1; then ok "user $AGENT exists (uid $(id -u "$AGENT"))"; else bad "user $AGENT does not exist"; fi
  for name in ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX; do
    [[ -n "${!name:-}" ]] && bad "$name is set in this shell (names only, value not shown)" || ok "$name is not set here"
  done
  if id "$AGENT" >/dev/null 2>&1; then
    # The agent's home is closed to the owner (750), so the owner cannot look inside it. Ask
    # as the agent where sudo allows; where it does not, say "cannot tell", not FAIL.
    if sudo -n -u "$AGENT" true 2>/dev/null; then
      for role in "${ROLES[@]}"; do
        sudo -n -u "$AGENT" test -d "/home/$AGENT/agents/$BOX/$role" && ok "home for $role exists" || bad "home for $role is missing"
      done
      sudo -n -u "$AGENT" test -f "/home/$AGENT/.claude/.credentials.json" && ok "agent login present (path only)" || bad "agent is not logged in yet"
    else
      note "cannot look inside /home/$AGENT without sudo: the role homes and the login are not checked"
    fi
    for role in "${ROLES[@]}"; do
      [[ -d "$STATE/$role" ]] && ok "state directory for $role exists" || bad "state directory for $role is missing: $STATE/$role"
    done
  fi
  # /etc/sudoers.d is closed to the owner, so ask through sudo (and say so if that is not possible)
  if sudo -n true 2>/dev/null; then
    sudo -n test -f "/etc/sudoers.d/$AGENT" && ok "sudo rule present" || bad "sudo rule missing"
  else
    note "cannot look into /etc/sudoers.d without sudo: the rule is not checked"
  fi
}

create() {
  say "== create (needs sudo; each command is printed first)"
  id "$AGENT" >/dev/null 2>&1 || run sudo useradd --create-home --shell /bin/bash "$AGENT"
  run sudo chmod 750 "/home/$AGENT"
  for role in "${ROLES[@]}"; do
    run sudo -u "$AGENT" mkdir -p "/home/$AGENT/agents/$BOX/$role"
    run mkdir -p "$STATE/$role"   # the caller's side: session id and lock (see agents.state_of)
  done
  local rule="$OWNER ALL=($AGENT) CWD=* NOPASSWD: $CLAUDE_BIN"
  printf '+ write /etc/sudoers.d/%s: %s\n' "$AGENT" "$rule"
  local tmp; tmp="$(mktemp)"; printf '%s\n' "$rule" >"$tmp"
  sudo visudo -cf "$tmp" >/dev/null
  sudo install -m 0440 -o root -g root "$tmp" "/etc/sudoers.d/$AGENT"; rm -f "$tmp"
  say
  say "Next, by the owner (a browser is needed once; the agent user is logged in to the SAME account):"
  say "  sudo -iu $AGENT claude      # then /login and follow the link; exit when it says logged in"
  say "Then: deploy/agent-user.sh check && deploy/agent-user.sh probe"
}

# The command line below is the one harness/agents.py builds for a role with run_as: the same
# sudo flags, no env -i, no bash -c. If the narrow sudo rule is wrong, this is where it shows.
agent_claude() { # $1 = role, then claude's own arguments
  local role="$1"; shift
  sudo -n -H -u "$AGENT" -D "/home/$AGENT/agents/$BOX/$role" -- "$CLAUDE_BIN" "$@"
}

result_of() { # print one field of the stream's result event
  python3 - "$1" "$2" <<'PY'
import json, sys
for line in open(sys.argv[1]):
    try: e = json.loads(line)
    except ValueError: continue
    if e.get("type") == "result":
        print(e.get(sys.argv[2], ""))
PY
}

probe() {
  say "== probe: two calls as $AGENT on the subscription (a few tokens each)"
  local flags=(--output-format stream-json --verbose --include-partial-messages --permission-prompts none)
  local out1 out2 sid1 sid2
  out1="$(mktemp)"; out2="$(mktemp)"
  agent_claude orchestrator -p 'Reply with exactly the word: pong' "${flags[@]}" >"$out1" || true
  sid1="$(result_of "$out1" session_id)"
  if [[ -z "$sid1" ]]; then bad "first call returned no result"; head -c 600 "$out1"; rm -f "$out1" "$out2"; return; fi
  ok "first call answered; session $sid1"
  agent_claude orchestrator -p 'What single word did I ask you to reply with?' --resume "$sid1" "${flags[@]}" >"$out2" || true
  python3 - "$out1" "$out2" <<'PY'
import json, sys
for label, path in (("first", sys.argv[1]), ("second", sys.argv[2])):
    events = []
    for line in open(path):
        try: events.append(json.loads(line))
        except ValueError: pass
    result = next((e for e in events if e.get("type") == "result"), None)
    if result is None:
        print(f"      {label}: no result; event types: {sorted({str(e.get('type')) for e in events})}"); continue
    print(f"      {label}: result keys = {sorted(result)}")
    print(f"      {label}: is_error = {result.get('is_error')}, usage = {json.dumps(result.get('usage'))}")
    print(f"      {label}: total_cost_usd = {result.get('total_cost_usd')}  (an estimate on a subscription)")
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    if init:
        print(f"      {label}: init keys = {sorted(init)}")
        for key in ("apiKeySource", "model", "permissionMode", "claude_code_version", "cwd"):
            print(f"      {label}: init.{key} = {init.get(key)!r}")
        for key in ("tools", "skills", "plugins", "slash_commands", "agents", "mcp_servers", "memory_paths"):
            value = init.get(key)
            names = [v.get("name", v) if isinstance(v, dict) else v for v in (value or [])]
            print(f"      {label}: init.{key} = {len(names)} {names[:12]}")
    print(f"      {label}: result.usage (raw) = {json.dumps(result.get('usage'))}")
    print(f"      {label}: result.modelUsage models = {sorted((result.get('modelUsage') or {}))}")
    print(f"      {label}: terminal_reason = {result.get('terminal_reason')}, permission_denials = {result.get('permission_denials')}")
PY
  sid2="$(result_of "$out2" session_id)"
  [[ "$sid2" == "$sid1" ]] && ok "the second call continued the same session" || bad "session changed: $sid1 -> $sid2"
  grep -qi "pong" "$out2" && ok "the second call remembered the first" || bad "the second call did not recall 'pong'"
  rm -f "$out1" "$out2"

  say "== leak checks: what the agent user must NOT be able to do"
  # A control first: if sudo itself fails, every "cannot" below would pass for the wrong reason.
  if sudo -n -u "$AGENT" test -r "/home/$AGENT"; then ok "control: the agent can read its own home"; else bad "control failed: sudo to $AGENT does not work, the checks below mean nothing"; return; fi
  local target
  for target in "/home/$OWNER/.ssh" "/home/$OWNER/.claude" \
                "/home/$OWNER/pantheon/castra/$BOX/cella/.env" \
                "/home/$OWNER/pantheon/castra/$BOX/cella/auth.json" \
                "/home/$OWNER/pantheon/castra/$BOX/cella/profiles/aurelius/.env"; do
    if [[ ! -e "$target" ]]; then note "skipped (not there): $target"; continue; fi
    if sudo -n -u "$AGENT" test -r "$target" 2>/dev/null; then bad "agent can read $target"; else ok "agent cannot read $target"; fi
  done
  if sudo -n -u "$AGENT" test -w "/home/$OWNER/$BOX" 2>/dev/null; then bad "agent can write the project /home/$OWNER/$BOX"; else ok "agent cannot write the project"; fi
  if [[ -S /var/run/docker.sock ]]; then
    if sudo -n -u "$AGENT" test -w /var/run/docker.sock 2>/dev/null; then bad "agent can use the docker socket (root on the host)"; else ok "agent cannot use the docker socket"; fi
  fi
  local groups; groups="$(id -nG "$AGENT")"
  if [[ " $groups " == *" docker "* || " $groups " == *" sudo "* || " $groups " == *" adm "* ]]; then bad "agent groups include a privileged one: $groups"; else ok "agent groups: $groups"; fi
  note "(the agent is given READ access to the project later, by an ACL: not part of this probe)"
}

trim() {
  say "== trim: what each switch takes off the fixed part of a call (one fresh call each, a few tokens of talk)"
  say "   Each row adds one switch to the rows above it. A switch the installed claude does not know"
  say "   is reported as rejected, not skipped silently."
  local base=(-p 'Reply with exactly the word: pong' --output-format stream-json --verbose --permission-prompts none --no-session-persistence)
  local names=() runs=()
  names+=("baseline");                 runs+=("")
  names+=("+ no MCP servers");         runs+=("--strict-mcp-config --mcp-config {\"mcpServers\":{}}")
  names+=("+ no slash commands/skills"); runs+=("--strict-mcp-config --mcp-config {\"mcpServers\":{}} --disable-slash-commands")
  names+=("+ four tools only");        runs+=("--strict-mcp-config --mcp-config {\"mcpServers\":{}} --disable-slash-commands --tools Bash,Read,Grep,Glob")
  names+=("+ own system prompt (measure only)"); runs+=("--strict-mcp-config --mcp-config {\"mcpServers\":{}} --disable-slash-commands --tools Bash,Read,Grep,Glob --system-prompt You_are_a_terse_assistant.")
  local i out err
  for i in "${!names[@]}"; do
    out="$(mktemp)"; err="$(mktemp)"
    # shellcheck disable=SC2086  # the switches are words on purpose: no spaces inside any value
    agent_claude orchestrator "${base[@]}" ${runs[$i]} >"$out" 2>"$err" || true
    python3 - "${names[$i]}" "$out" "$err" <<'PY'
import json, sys
name, out, err = sys.argv[1:4]
events = []
for line in open(out):
    try: events.append(json.loads(line))
    except ValueError: pass
result = next((e for e in events if e.get("type") == "result"), None)
if result is None or result.get("is_error"):
    reason = (open(err).read().strip().splitlines() or ["no output"])[-1][:160]
    if result is not None: reason = str(result.get("result"))[:160]
    print(f"      {name:38s} REJECTED/FAILED: {reason}"); sys.exit()
init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
u = result.get("usage") or {}
total = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
counts = " ".join(f"{k[:5]}={len(init.get(k) or [])}" for k in ("tools", "skills", "plugins", "slash_commands", "mcp_servers"))
print(f"      {name:38s} total_in={total:6d} (new={u.get('cache_creation_input_tokens')}, cached={u.get('cache_read_input_tokens')})  {counts}  key={init.get('apiKeySource')}")
PY
    rm -f "$out" "$err"
  done
  note "total_in = input + cache write + cache read: everything the model was sent for one trivial call."
  note "A row that still shows the same skill/plugin counts means that switch did not remove them."
}

guard() {
  local from="${PANTHEON_GUARD_SOURCE:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/harness/profiles/aurelius-guard.py}"
  local to="${PANTHEON_GUARD_PATH:-/usr/local/lib/pantheon/guard.py}"
  [[ -f "$from" ]] || { say "no lock script at $from"; exit 2; }
  say "== guard: $from -> $to (owned by root: the agent can run it, not edit it)"
  run sudo install -D -m 0755 -o root -g root "$from" "$to"
  say "Put this in persona/agents.toml for each role:  guard = \"$to\""
}

case "${1:-check}" in
  check) check ;;
  create) create ;;
  probe) probe ;;
  trim) trim ;;
  guard) guard ;;
  *) say "usage: $0 check|create|probe|trim|guard"; exit 2 ;;
esac
exit "$FAILED"
