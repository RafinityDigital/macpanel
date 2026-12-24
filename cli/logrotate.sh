#!/bin/bash
# Rotasi log tanpa sudo. Dijalankan harian oleh launchd (com.macminiops.logrotate).
# Aturan: bila file > LIMIT_KB -> salin ke <file>.<timestamp>.gz lalu kosongkan (copytruncate, aman untuk proses yang masih menulis).
# Simpan KEEP salinan terbaru. Nginx: setelah rotasi kirim 'nginx -s reopen'.
# Log akses per situs dibaca ekornya oleh halaman Trafik (8 MB terakhir) dan Log: batasnya lebih besar, dan SITE_KEEP_KB terakhir tetap di tempat.
set -u
export PATH=/opt/homebrew/bin:$PATH
LIMIT_KB=${LIMIT_KB:-5120}; KEEP=${KEEP:-5}
SITE_LIMIT_KB=${SITE_LIMIT_KB:-20480}; SITE_KEEP_KB=${SITE_KEEP_KB:-8192}
LOGS=(
  /opt/homebrew/var/log/nginx/access.log
  /opt/homebrew/var/log/nginx/panel-timing.log
  /opt/homebrew/var/log/nginx/error.log
  /opt/homebrew/var/log/netdata/collector.log
  /opt/homebrew/var/log/netdata/daemon.log
  /opt/homebrew/var/log/netdata/access.log
  /opt/homebrew/var/log/redis.log
  /opt/homebrew/var/log/php-fpm.log
  /opt/homebrew/var/log/mailpit.log
  "$HOME/Library/Logs/uptime-kuma.log"
  "$HOME/Library/Logs/hermes-dashboard.log"
  "$HOME/Library/Logs/portal-build.log"
  "$HOME/Library/Logs/panel.log"
  "$HOME/Library/Logs/9router.log"
  "$HOME/Library/Logs/mariadb.log"
  "$HOME/Library/Logs/mysql.log"
  "$HOME/Library/Logs/colima.log"
  "$HOME/Library/Logs/regproxy.log"
)
# glob (kosong bila belum ada): agen MacPanel (backup, pembaruan otomatis, DoH, penjaga, ...), worker/cron, pool PHP-FPM dev, Apache, PostgreSQL,
# dan log galat/slow log MySQL serta MariaDB di datadir (nama berisi hostname).
# koneksi proxy: proxy-tor-notice.log SENGAJA tidak ikut; persen kesiapan Tor dibaca dari sana, jadi mengosongkannya membuat Tor tampak belum siap
for g in "$HOME"/Library/Logs/macminiops-*.log "$HOME"/Library/Logs/macminiops/proxy-*.log "$HOME"/Library/Logs/lab/*.log \
  /opt/homebrew/var/log/php-fpm-dev-*.log /opt/homebrew/var/log/httpd/*.log /opt/homebrew/var/log/postgresql@*.log \
  /opt/homebrew/var/mysql*/*.err /opt/homebrew/var/mysql*/*slow.log /opt/homebrew/var/mariadb*/*.err /opt/homebrew/var/mariadb*/*slow.log; do
  [ -f "$g" ] && [ "${g##*/}" != proxy-tor-notice.log ] && LOGS+=("$g")
done
ts=$(date +%Y%m%d-%H%M%S); rotated=0

# rotate <berkas> <batas KB> <KB ekor yang dibiarkan di tempat>
rotate() {
  local f="$1" limit="$2" tail_kb="$3" kb size keep snap ok=0
  [ -f "$f" ] || return 0
  kb=$(( $(stat -f %z "$f") / 1024 ))
  [ "$kb" -gt "$limit" ] || return 0
  if [ "$tail_kb" -eq 0 ]; then
    if gzip -c "$f" > "$f.$ts.gz"; then : > "$f"; ok=1; fi
  else
    # Dipotong di batas baris dari satu salinan: tiap baris ada di arsip ATAU di log, tidak di keduanya.
    snap="$f.rotasi"
    if cp "$f" "$snap" && tail -c $((tail_kb * 1024)) "$snap" | tail -n +2 > "$snap.ekor"; then
      size=$(stat -f %z "$snap"); keep=$(stat -f %z "$snap.ekor")
      if head -c $((size - keep)) "$snap" | gzip -c > "$f.$ts.gz"; then : > "$f"; cat "$snap.ekor" >> "$f"; ok=1; fi
    fi
    rm -f "$snap" "$snap.ekor"
  fi
  if [ "$ok" = 0 ]; then rm -f "$f.$ts.gz"; echo "GAGAL dirotasi: $f" >&2; return 0; fi   # disk penuh: arsip setengah jadi dibuang, log dibiarkan
  echo "rotated $f (${kb} KB)"; rotated=$((rotated+1))
  # shellcheck disable=SC2012 # nama arsip dibuat skrip ini sendiri
  ls -1t "$f".*.gz 2>/dev/null | tail -n +$((KEEP+1)) | while IFS= read -r old; do rm -f "$old"; done
}

for f in "${LOGS[@]}"; do rotate "$f" "$LIMIT_KB" 0; done
for f in /opt/homebrew/var/log/nginx/sites/*.log; do rotate "$f" "$SITE_LIMIT_KB" "$SITE_KEEP_KB"; done
# RustDesk merotasi log hariannya sendiri tetapi tidak pernah menghapus; buang yang lebih tua dari 14 hari (milik user, bukan sistem)
if [ -d "$HOME/Library/Logs/RustDesk" ]; then
  n=$(find "$HOME/Library/Logs/RustDesk" -type f -name 'RustDesk_r*.log' -mtime +14 2>/dev/null | wc -l | tr -d ' ')
  [ "$n" -gt 0 ] && find "$HOME/Library/Logs/RustDesk" -type f -name 'RustDesk_r*.log' -mtime +14 -delete 2>/dev/null && echo "RustDesk: $n log lama dihapus"
fi
if [ "$rotated" -gt 0 ] && pgrep -f 'nginx: master' >/dev/null; then nginx -s reopen 2>/dev/null; fi
echo "$(date '+%F %T') logrotate selesai: $rotated file dirotasi"
