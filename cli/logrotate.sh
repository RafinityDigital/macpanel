#!/bin/bash
# Log rotation without sudo. Run daily by launchd (com.macminiops.logrotate).
# Only logs written by MacPanel or by the services it manages. Logs of other programs are not read, truncated, or deleted.
# Rule: when a file > LIMIT_KB -> copy it to <file>.<timestamp>.gz, then empty it (copytruncate, safe for processes that are still writing).
# Keep the newest KEEP copies. Nginx: send 'nginx -s reopen' after the rotation.
# The Traffic page (last 8 MB) and the Log page read the tail of the access log of each site: its limit is higher, and the last SITE_KEEP_KB stay in place.
set -u
umask 077   # an archive is as private as its log: a slow query log holds values from the databases, and the folder of MariaDB is open to other accounts
export PATH=/opt/homebrew/bin:$PATH
LIMIT_KB=${LIMIT_KB:-5120}; KEEP=${KEEP:-5}
SITE_LIMIT_KB=${SITE_LIMIT_KB:-20480}; SITE_KEEP_KB=${SITE_KEEP_KB:-8192}
# How many days the visits of the sites are kept is a setting of the panel (at most 30), and the panel deletes what is older. Five copies are five busy days.
SITE_KEEP=${SITE_KEEP:-31}
LOGS=(
  /opt/homebrew/var/log/nginx/access.log
  /opt/homebrew/var/log/nginx/panel-timing.log
  /opt/homebrew/var/log/nginx/macpanel-sites.log
  /opt/homebrew/var/log/nginx/macpanel-forms.log
  /opt/homebrew/var/log/nginx/error.log
  /opt/homebrew/var/log/netdata/collector.log
  /opt/homebrew/var/log/netdata/daemon.log
  /opt/homebrew/var/log/netdata/access.log
  /opt/homebrew/var/log/redis.log
  /opt/homebrew/var/log/php-fpm.log
  /opt/homebrew/var/log/mailpit.log
  "$HOME/Library/Logs/uptime-kuma.log"
  "$HOME/Library/Logs/panel.log"
  "$HOME/Library/Logs/9router.log"
  "$HOME/Library/Logs/mariadb.log"
  "$HOME/Library/Logs/mysql.log"
  "$HOME/Library/Logs/colima.log"
  "$HOME/Library/Logs/regproxy.log"
)
# globs (empty when there is none yet): MacPanel agents (backup, automatic updates, DoH, guard, ...), worker/cron, PHP-FPM dev pools, Apache, PostgreSQL, and
# the error logs/slow logs of MySQL and MariaDB in the datadir (the name contains the hostname).
# proxy connections: proxy-tor-notice.log is left out ON PURPOSE; the Tor readiness percentage is read from it, so emptying it would make Tor look not ready yet
for g in "$HOME"/Library/Logs/macminiops-*.log "$HOME"/Library/Logs/macminiops/proxy-*.log "$HOME"/Library/Logs/lab/*.log \
  /opt/homebrew/var/log/php-fpm-dev-*.log /opt/homebrew/var/log/httpd/*.log /opt/homebrew/var/log/postgresql@*.log \
  /opt/homebrew/var/mysql*/*.err /opt/homebrew/var/mysql*/*slow.log /opt/homebrew/var/mariadb*/*.err /opt/homebrew/var/mariadb*/*slow.log; do
  [ -f "$g" ] && [ "${g##*/}" != proxy-tor-notice.log ] && LOGS+=("$g")
done
ts=$(date +%Y%m%d-%H%M%S); rotated=0

# rotate <file> <limit in KB> <KB of the tail that stay in place> <copies>
rotate() {
  local f="$1" limit="$2" tail_kb="$3" copies="$4" kb size keep snap ok=0
  [ -f "$f" ] || return 0
  kb=$(( $(stat -f %z "$f") / 1024 ))
  [ "$kb" -gt "$limit" ] || return 0
  if [ "$tail_kb" -eq 0 ]; then
    if gzip -c "$f" > "$f.$ts.gz"; then : > "$f"; ok=1; fi
  else
    # Cut at a line boundary from one copy: every line is in the archive OR in the log, not in both.
    snap="$f.rotasi"
    if cp "$f" "$snap" && tail -c $((tail_kb * 1024)) "$snap" | tail -n +2 > "$snap.ekor"; then
      size=$(stat -f %z "$snap"); keep=$(stat -f %z "$snap.ekor")
      if head -c $((size - keep)) "$snap" | gzip -c > "$f.$ts.gz"; then : > "$f"; cat "$snap.ekor" >> "$f"; ok=1; fi
    fi
    rm -f "$snap" "$snap.ekor"
  fi
  if [ "$ok" = 0 ]; then rm -f "$f.$ts.gz"; echo "GAGAL dirotasi: $f" >&2; return 0; fi   # disk full: the half-made archive is dropped, the log is left alone
  echo "rotated $f (${kb} KB)"; rotated=$((rotated+1))
  # shellcheck disable=SC2012 # this script chose the archive names itself
  ls -1t "$f".*.gz 2>/dev/null | tail -n +$((copies+1)) | while IFS= read -r old; do rm -f "$old"; done
}

# Archives made before the umask above, and logs made by the server itself, which lets the group read them.
chmod go-rwx /opt/homebrew/var/mariadb*/*slow.log{,.*.gz} /opt/homebrew/var/mysql*/*slow.log{,.*.gz} 2>/dev/null
for f in "${LOGS[@]}"; do
  case "$f" in */macpanel-sites.log) rotate "$f" "$LIMIT_KB" 0 "$SITE_KEEP" ;; */macpanel-forms.log) rotate "$f" "$SITE_LIMIT_KB" "$SITE_KEEP_KB" "$SITE_KEEP" ;; *) rotate "$f" "$LIMIT_KB" 0 "$KEEP" ;; esac
done
for f in /opt/homebrew/var/log/nginx/sites/*.log; do rotate "$f" "$SITE_LIMIT_KB" "$SITE_KEEP_KB" "$SITE_KEEP"; done
if [ "$rotated" -gt 0 ] && pgrep -f 'nginx: master' >/dev/null; then nginx -s reopen 2>/dev/null; fi
echo "$(date '+%F %T') logrotate selesai: $rotated file dirotasi"
