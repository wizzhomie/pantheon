#!/bin/sh
# One-time, as root: the secrets page (ADR-104), as ubuntu, on the tailnet address only.
set -eu
here=$(dirname "$0")
install -m 644 "$here/pantheon-secrets.service" /etc/systemd/system/pantheon-secrets.service
systemctl daemon-reload
systemctl enable --now pantheon-secrets.service
