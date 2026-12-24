#!/bin/bash
# MacPanel, mode "Semua aplikasi": hentikan darurat. Tidak butuh panel, internet, atau Tailscale.
#   sudo /bin/bash @DIR@/stop.sh
# Mode ini tidak menyala lagi sendiri, juga sesudah Mac dimulai ulang; layanannya baru dimuat lagi saat itu atau saat dipasang ulang.
set -u
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
DIR="@DIR@"
[ "$(id -u)" = 0 ] || { echo "jalankan dengan sudo" >&2; exit 1; }

rm -f "$DIR/run/kept"
launchctl bootout system/@LABEL@ 2>/dev/null
for _ in {1..35}; do launchctl print system/@LABEL@ >/dev/null 2>&1 || break; sleep 1; done
pkill -KILL -U 0 -x macpanel-tun
# Rute kita, juga bila catatannya hilang. Rute TUN sendiri hilang bersama prosesnya.
for f in pass fence; do
  if [ -f "$DIR/run/$f" ]; then
    while IFS= read -r line; do
      # shellcheck disable=SC2086  # tiap kata satu argumen; berkasnya hanya ditulis root
      route -n delete ${line#-reject } >/dev/null 2>&1
    done <"$DIR/run/$f"
    rm -f "$DIR/run/$f"
  fi
done
route -n delete -inet -net 0.0.0.0/1 127.0.0.1 >/dev/null 2>&1
route -n delete -inet -net 128.0.0.0/1 127.0.0.1 >/dev/null 2>&1
route -n delete -inet6 -net ::/1 ::1 >/dev/null 2>&1
route -n delete -inet6 -net 8000::/1 ::1 >/dev/null 2>&1
route -n delete -inet6 -net 2000::/3 ::1 >/dev/null 2>&1
if [ -d "$DIR/box" ]; then
  echo '{"v":1,"state":"off","reason":"emergency","port":0,"strict":false,"answers":true,"left":0,"since":'"$(date +%s)"',"beat":'"$(date +%s)"',"nonce":"","changed":""}' >"$DIR/box/status.json"
fi

echo "Dihentikan. Rute bawaan sekarang:"
netstat -rn -f inet | awk '$1 == "default"'
if [ -s "$DIR/run/before.route4" ]; then echo "Sebelum mode ini dinyalakan: $(cat "$DIR/run/before.route4")"; fi
if /usr/bin/perl -e 'alarm shift; exec @ARGV' 5 route -n get 1.1.1.1 2>/dev/null | grep -q 'interface: utun233'; then
  echo "GAGAL: rute masih menunjuk ke TUN. Mulai ulang Mac untuk membersihkannya."
  exit 1
fi
echo "OK: lalu lintas kembali ke jalur biasa."
