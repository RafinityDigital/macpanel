#!/bin/bash
# Recover a PostgreSQL that does not come up because of a stale postmaster.pid (usually after a power cut: the PID in that file is used by another process, so
# postgres refuses to start and KeepAlive repeats the failure).
# Safe: acts only when there is NO postgres process for this data dir and the PID in the file is not postgres.
# The file is not deleted, only renamed to postmaster.pid.stale.<time>.
# Variables for tests: PGDATA, PG_LABEL, KICK (a command that replaces launchctl kickstart).
PGDATA="${PGDATA:-/opt/homebrew/var/postgresql@17}"
PG_LABEL="${PG_LABEL:-sh.brew.postgresql@17}"
# The active version can change (`macpanel db switch`) after this agent was installed: follow the record, not the value from the installation.
VER="$(sed -n 's/.*"pgsql": *"\([0-9]\{1,2\}\)".*/\1/p' "${MACPANEL_DB_VERSIONS:-$HOME/.config/macminiops/db-versions.json}" 2>/dev/null | head -n1)"
case "$VER:$PGDATA:$PG_LABEL" in [0-9]*:*@[0-9]*:*@[0-9]*) PGDATA="${PGDATA%@*}@$VER"; PG_LABEL="${PG_LABEL%@*}@$VER";; esac
F="$PGDATA/postmaster.pid"
[ -f "$F" ] || exit 0
pid="$(head -n1 "$F" 2>/dev/null | tr -dc '0-9')"
[ -n "$pid" ] || exit 0
# 1. The PID in the file is still a postgres process: the service is healthy.
# -ww: `ps` on Linux (CI) cuts lines at COLUMNS; on macOS output through a pipe is not cut anyway.
if ps -ww -p "$pid" -o command= 2>/dev/null | grep -q 'postgres'; then exit 0; fi
# 2. Another postgres uses this data dir: do not touch it.
if pgrep -f "postgres -D $PGDATA" >/dev/null 2>&1; then exit 0; fi
ts="$(date +%Y%m%d-%H%M%S)"
mv "$F" "$F.stale.$ts" || exit 1
echo "$(date '+%F %T') postmaster.pid basi (pid $pid bukan postgres) dipindah ke postmaster.pid.stale.$ts; menyalakan ulang $PG_LABEL"
if [ -n "$KICK" ]; then $KICK "$PG_LABEL"; else launchctl kickstart -k "gui/$(id -u)/$PG_LABEL"; fi
# clean up old copies (keep the newest 5)
ls -1t "$PGDATA"/postmaster.pid.stale.* 2>/dev/null | tail -n +6 | while read -r f; do rm -f "$f"; done
exit 0
