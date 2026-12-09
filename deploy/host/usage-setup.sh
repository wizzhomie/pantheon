#!/bin/sh
# One-time, as root: the guests' token meter (ADR-102). The meter is a root-owned copy of
# harness/usage.py (standard library only), so neither an agent nor the harness's checkout
# can change what runs as root.
set -eu
here=$(dirname "$0")
install -d -m 755 /srv/pantheon/usage
install -m 644 "$here/../../harness/usage.py" /usr/local/lib/pantheon/usage-meter.py
install -m 644 "$here/pantheon-usage.service" /etc/systemd/system/pantheon-usage.service
install -m 644 "$here/pantheon-usage.timer" /etc/systemd/system/pantheon-usage.timer
systemctl daemon-reload
systemctl enable --now pantheon-usage.timer
systemctl start pantheon-usage.service
