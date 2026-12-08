#!/bin/sh
# Refresh the agents' read-only copies (ADR-097, widened by ADR-101). Run as ubuntu by
# pantheon-mirror.service every minute.
#
#   /srv/pantheon/mirror/<box>            the project, tracked files only (never .env or runtime data)
#   /srv/pantheon/mirror/pantheon         the harness itself, tracked files only: code, docs, ADRs
#   /srv/pantheon/mirror/castra/<box>     the box's records: tasks, verdicts, acts, journal, persona
#
# The records copy leaves out what holds secrets or sessions: cella (keys, provider state),
# ui (its token), claude (the agents' sessions and keys) and compose.yaml. It is readable by the
# group pantheon-readers only: the two agents, not pantheon-run, whose code is a change under
# test and must not read the hidden check of its own task. The group comes from the directory's
# setgid bit, made once by readers-setup.sh.
set -eu
HARNESS=/home/ubuntu/pantheon
MIRROR=/srv/pantheon/mirror
BOXES="docflow:accept/base"

fresh() {  # fresh <source repo> <ref> <copy>
  [ -d "$3/.git" ] || git clone -q --no-checkout "$1" "$3"
  git -C "$3" fetch -q "$1" "$2"
  git -C "$3" reset -q --hard FETCH_HEAD
}

fresh "$HARNESS" main "$MIRROR/pantheon"

for entry in $BOXES; do
  box=${entry%%:*}
  branch=${entry#*:}
  project=$(sed -n 's/^project *= *"\(.*\)"/\1/p' "$HARNESS/castra/$box/castrum.toml")
  fresh "$project" "$branch" "$MIRROR/$box"
  records="$MIRROR/castra/$box"
  mkdir -p "$records"
  rsync -rlt --delete --chmod=Dg+rxs,Fg+r,o-rwx \
    --exclude=/cella --exclude=/ui --exclude=/claude --exclude=/compose.yaml \
    "$HARNESS/castra/$box/" "$records/"
done
