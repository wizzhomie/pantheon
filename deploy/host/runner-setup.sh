#!/usr/bin/env bash
# The runner user (ADR-100): the only user that runs code a draft or a patch brought in.
# It owns nothing, reads no secret, is fenced from the metadata service with the agents
# (group pantheon-agents, see agent-fence) and gets its tools from a root-owned folder.
#   sudo deploy/host/runner-setup.sh <project venv> <chromium dir>
# e.g. sudo deploy/host/runner-setup.sh /home/ubuntu/docflow/.venv \
#        /home/ubuntu/.cache/ms-playwright/chromium_headless_shell-1148/chrome-linux
set -euo pipefail
VENV="${1:?the venv of the project, to copy}"
CHROMIUM="${2:?a chrome-linux folder with headless_shell}"
TOOLS=/srv/pantheon/tools
if ! id pantheon-run >/dev/null 2>&1; then
  useradd --system --user-group --create-home --home-dir /srv/pantheon/run \
    --shell /usr/sbin/nologin -G pantheon-agents pantheon-run
fi
chmod 750 /srv/pantheon/run
mkdir -p "$TOOLS"
# A venv copied whole still runs when its own python is called: `python -m <module>`.
cp -a "$VENV" "$TOOLS/docflow-venv.new" && rm -rf "$TOOLS/docflow-venv" && mv "$TOOLS/docflow-venv.new" "$TOOLS/docflow-venv"
cp -a "$CHROMIUM" "$TOOLS/chromium.new" && rm -rf "$TOOLS/chromium" && mv "$TOOLS/chromium.new" "$TOOLS/chromium"
chown -R root:root "$TOOLS"
chmod -R go-w,a+rX "$TOOLS"
