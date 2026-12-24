#!/bin/bash
# wait-jobs.sh <kalimat>: tunggu job panel selesai sebelum panelnya diganti (dipakai deploy.sh dan install.sh). Keluar 1 = masih ada yang berjalan.
# Panel yang dihentikan memutus keluaran job yang sedang berjalan (backup, pembaruan paket, ganti versi database), sedangkan panel baru menganggap
# job itu sudah mati dan mengizinkan aksi lain berjalan bersamaan dengannya. Panel yang mati tidak punya job. DEPLOY_NOW=1: jangan menunggu.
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
