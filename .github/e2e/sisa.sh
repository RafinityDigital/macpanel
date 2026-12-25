#!/bin/bash
# Sebutkan yang tertinggal dari MacPanel di Mac ini. Tanpa keluaran dan keluar 0 = bersih. Hanya membaca, tidak mengubah apa pun.
# Dipakai e2e.yml sebelum memasang (membuktikan runner memang bersih) dan sesudah `lab uninstall --level 3`.
set -u
shopt -s nullglob
B=${MACPANEL_BREW_PREFIX:-/opt/homebrew}
kotor=0
sisa() { echo "tertinggal: $*"; kotor=1; }

while read -r l; do sisa "LaunchAgent $l masih termuat"; done < <(launchctl list | awk '{print $3}' | grep -E '^com\.(macminiops|lab)\.')
for f in "$HOME"/Library/LaunchAgents/com.{macminiops,lab}.*; do sisa "$f"; done
for f in "$HOME/MacPanel" "$HOME/.config/macminiops" "$HOME/.cache/macpanel" "$B/bin/lab" "$B/bin/panelctl" /etc/resolver/lab /Library/MacPanelTun /Library/MacPanelDNS /Library/LaunchDaemons/com.macminiops.dnsmasq.plist; do
  if [ -e "$f" ] || [ -L "$f" ]; then sisa "$f"; fi
done
if [ -L "$B/etc/nginx/nginx.conf" ]; then sisa "$B/etc/nginx/nginx.conf masih tautan ke folder panel"; fi
for p in 80 443 3306 3307 5432 6379 9100 9101; do
  if nc -z 127.0.0.1 "$p" > /dev/null 2>&1; then sisa "port $p masih dilayani"; fi
done
if security find-generic-password -a panel -s panel-totp-key > /dev/null 2>&1; then sisa "kunci 2FA di Keychain"; fi
exit "$kotor"
