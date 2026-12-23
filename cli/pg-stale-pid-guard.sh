#!/bin/bash
# Pulihkan PostgreSQL yang tidak mau naik karena postmaster.pid basi (biasanya setelah mati listrik:
# PID di berkas itu dipakai proses lain, jadi postgres menolak start dan KeepAlive mengulang gagal).
# Aman: hanya bertindak bila TIDAK ada proses postgres untuk data dir ini dan PID di berkas bukan postgres.
# Berkas tidak dihapus, hanya diganti nama menjadi postmaster.pid.stale.<waktu>.
# Variabel untuk tes: PGDATA, PG_LABEL, KICK (perintah pengganti launchctl kickstart).
PGDATA="${PGDATA:-/opt/homebrew/var/postgresql@17}"
PG_LABEL="${PG_LABEL:-sh.brew.postgresql@17}"
F="$PGDATA/postmaster.pid"
[ -f "$F" ] || exit 0
pid="$(head -n1 "$F" 2>/dev/null | tr -dc '0-9')"
[ -n "$pid" ] || exit 0
# 1. PID di berkas masih proses postgres: layanan sehat.
# -ww: `ps` di Linux (CI) memotong baris menurut COLUMNS; di macOS keluaran lewat pipa memang tidak dipotong.
if ps -ww -p "$pid" -o command= 2>/dev/null | grep -q 'postgres'; then exit 0; fi
# 2. Ada postgres lain yang memakai data dir ini: jangan sentuh.
if pgrep -f "postgres -D $PGDATA" >/dev/null 2>&1; then exit 0; fi
ts="$(date +%Y%m%d-%H%M%S)"
mv "$F" "$F.stale.$ts" || exit 1
echo "$(date '+%F %T') postmaster.pid basi (pid $pid bukan postgres) dipindah ke postmaster.pid.stale.$ts; menyalakan ulang $PG_LABEL"
if [ -n "$KICK" ]; then $KICK "$PG_LABEL"; else launchctl kickstart -k "gui/$(id -u)/$PG_LABEL"; fi
# bersihkan salinan lama (simpan 5 terbaru)
ls -1t "$PGDATA"/postmaster.pid.stale.* 2>/dev/null | tail -n +6 | while read -r f; do rm -f "$f"; done
exit 0
