#!/bin/sh
# One-time, as root: the folder for a box's open keys (ADR-105). The secrets page, as ubuntu,
# writes the file; the agents read it through the readers group (setgid). Cheap keys only.
# Usage: open-keys-setup.sh <box>
set -eu
box=${1:?the box}
install -d -o root -g root -m 755 /srv/pantheon/keys
install -d -o ubuntu -g pantheon-readers -m 2750 "/srv/pantheon/keys/$box"
