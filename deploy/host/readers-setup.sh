#!/bin/sh
# One-time, as root: the group that may read the box records copy (ADR-101). The two agents
# are in it; pantheon-run is not. The records directory belongs to ubuntu (the mirror writes
# it) and carries the group through its setgid bit, so ubuntu need not be a member.
set -eu
getent group pantheon-readers >/dev/null || groupadd --system pantheon-readers
for user in "$@"; do usermod -aG pantheon-readers "$user"; done
install -d -o ubuntu -g pantheon-readers -m 2750 /srv/pantheon/mirror/castra
install -m 755 "$(dirname "$0")/mirror.sh" /usr/local/lib/pantheon/mirror.sh
install -m 644 "$(dirname "$0")/pantheon-mirror.service" /etc/systemd/system/pantheon-mirror.service
systemctl daemon-reload
