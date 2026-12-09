#!/bin/sh
# One-time, as root: each guest's drop folder (ADR-101). The agent writes it; the door, which
# runs as ubuntu, reads it through the group and the setgid bit; the other agent and the runner
# cannot. Usage: drop-setup.sh <box> <role>:<user> [<role>:<user> ...]
set -eu
box=${1:?the box}
shift
install -d -o root -g root -m 755 /srv/pantheon/drop "/srv/pantheon/drop/$box"
for pair in "$@"; do
  role=${pair%%:*}
  user=${pair#*:}
  install -d -o "$user" -g ubuntu -m 2750 "/srv/pantheon/drop/$box/$role"
done
