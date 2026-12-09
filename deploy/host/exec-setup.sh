#!/bin/sh
# One-time, as root: the area where the Claude executor's copies live (ADR-103). The harness,
# which runs as ubuntu, clones the project here; the agent user that holds the subscription login
# edits the copy through its own group (setgid, so every file carries it); nobody else enters.
# Copies are removed after each call; tmpfiles sweeps whatever a killed call left behind.
# Usage: exec-setup.sh <box> <user>
set -eu
box=${1:?the box}
user=${2:?the agent user with the subscription login}
group=$(id -gn "$user")
install -d -o ubuntu -g ubuntu -m 755 /srv/pantheon/exec
install -d -o ubuntu -g "$group" -m 2770 "/srv/pantheon/exec/$box"
printf 'e /srv/pantheon/exec/%s - - - 1d\n' "$box" > "/etc/tmpfiles.d/pantheon-exec-$box.conf"
