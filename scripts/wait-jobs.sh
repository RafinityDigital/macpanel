#!/bin/bash
# wait-jobs.sh <sentence>: wait for panel jobs to finish before the panel is replaced (used by deploy.sh and install.sh). Exit 1 = something is still running.
# Stopping the panel cuts off the output of a running job (backup, package update, database version change), while the new panel assumes that the job is dead
# and lets other actions run at the same time. A panel that is down has no jobs. DEPLOY_NOW=1: do not wait.
set -euo pipefail
DB="$HOME/.config/macminiops/panel/panel.db"
[ "${DEPLOY_NOW:-0}" != 1 ] || exit 0
launchctl print "gui/$(id -u)/com.macminiops.panel" >/dev/null 2>&1 || exit 0
for ((i = 0; ; i++)); do
  JOBS="$(sqlite3 -readonly "$DB" "SELECT group_concat(action, ', ') FROM jobs WHERE status IN ('berjalan','antre')" 2>/dev/null || true)"
  [ -n "$JOBS" ] || exit 0
  [ "$i" != 0 ] || echo "$1: $JOBS"
  [ "$i" -lt $((${DEPLOY_WAIT:-1800} / 5)) ] || exit 1
  sleep 5
done
