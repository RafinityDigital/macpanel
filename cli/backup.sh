#!/bin/bash
MP="${MACPANEL_HOME:-$HOME/MacPanel}"
# Backup staging: ~/MacPanel/wwwroot + DB dumps + dotfiles -> ~/MacPanel/backup/staging/<timestamp>/
# Bukan backup sungguhan sampai disalin ke media lain (disk eksternal / cloud). Lihat DEST di bawah.
# Private key SSH SENGAJA tidak ikut. Kata sandi DB tidak ikut dicetak ke log.
set -euo pipefail
export PATH=/opt/homebrew/bin:$PATH
TS=$(date +%Y%m%d-%H%M%S)
KEEP=7
CONF="$HOME/.config/macminiops/backup.conf"
# Lokasi backup AKTIF (satu lokasi): BACKUP_DIR di backup-dest.conf; kosong = disk internal. Disk eksternal: <BACKUP_DIR>/macmini-backup/<TS>.
DEST_CONF="$HOME/.config/macminiops/backup-dest.conf"
BACKUP_DIR=""
if [ -f "$DEST_CONF" ]; then BACKUP_DIR=$(sed -n 's/^BACKUP_DIR=\(\/Volumes\/.*\)$/\1/p' "$DEST_CONF" | head -1); fi
LASTJSON="$HOME/.config/macminiops/backup-last.json"
if [ -n "$BACKUP_DIR" ]; then
  ROOTDIR="$BACKUP_DIR/macmini-backup"
  VOLX="/Volumes/$(echo "${BACKUP_DIR#/Volumes/}" | cut -d/ -f1)"
  if ! grep -qF " on $VOLX (" <<<"$(mount)" || [ ! -d "$BACKUP_DIR" ]; then
    # dipicu saat ada disk lain dicolok: diam saja. Jadwal/manual: catat dan beri tahu.
    [ -n "${BACKUP_ON_MOUNT:-}" ] && exit 0
    printf '{"ok":false,"loc":"%s","at":%s,"error":"lokasi tidak ditemukan"}\n' "$BACKUP_DIR" "$(date +%s)" > "$LASTJSON"; chmod 600 "$LASTJSON"
    echo "PERINGATAN: lokasi backup $BACKUP_DIR tidak ditemukan (disk dicabut?). Backup dilewati; berjalan otomatis saat disk dicolok."
    [ -n "${BACKUP_FORCE:-}" ] && exit 3
    exit 0
  fi
else
  ROOTDIR="$MP/backup/staging"
  [ -n "${BACKUP_ON_MOUNT:-}" ] && exit 0   # pemicu saat disk dicolok hanya untuk lokasi eksternal
fi
# Folder ada tetapi isinya ditolak: izin macOS. Dulu skrip berhenti di sini tanpa pesan.
if [ -d "$ROOTDIR" ] && ! ls "$ROOTDIR" >/dev/null 2>&1; then
  printf '{"ok":false,"loc":"%s","at":%s,"error":"macOS menolak akses ke lokasi backup"}\n' "$BACKUP_DIR" "$(date +%s)" > "$LASTJSON"; chmod 600 "$LASTJSON"
  echo "GAGAL: macOS menolak akses ke $ROOTDIR. Jalankan backup dari panel, atau perbaiki jadwalnya: lab setup upgrade"
  exit 4
fi
if [ -f "$CONF" ]; then K=$(sed -n 's/^KEEP=\([0-9]\{1,3\}\)$/\1/p' "$CONF" | head -1); [ -n "$K" ] && [ "$K" -ge 1 ] && KEEP=$K; fi
# Jadwal otomatis (bukan manual `lab backup run`, yang mengirim BACKUP_FORCE=1): hormati ENABLED dan EVERY_DAYS
if [ -z "${BACKUP_FORCE:-}" ]; then
  EN=""; EV=""
  if [ -f "$CONF" ]; then
    EN=$(sed -n 's/^ENABLED=\([01]\)$/\1/p' "$CONF" | head -1); EV=$(sed -n 's/^EVERY_DAYS=\([0-9]\{1,2\}\)$/\1/p' "$CONF" | head -1)
  fi
  [ "${EN:-1}" = 0 ] && { echo "backup otomatis dimatikan; dilewati"; exit 0; }
  # mode "disk dicolok" (BACKUP_ON_MOUNT): hanya bila backup memang sudah waktunya, jadi mencolok disk tidak memicu backup tiap kali
  if [ "${EV:-1}" -gt 1 ] 2>/dev/null || [ -n "${BACKUP_ON_MOUNT:-}" ]; then
    EV=${EV:-1}
    LAST=$(ls -1d "$ROOTDIR"/20* 2>/dev/null | tail -1) || true   # belum ada backup = backup pertama, bukan kegagalan
    if [ -n "$LAST" ] && [ $(( $(date +%s) - $(stat -f %m "$LAST") )) -lt $(( EV * 86400 - 7200 )) ]; then echo "backup terakhir kurang dari $EV hari; dilewati"; exit 0; fi
  fi
fi

# Kunci: jadwal 02:30 dan pemicu disk-dicolok tidak boleh berjalan bersamaan
LOCK="$MP/backup/.lock"
mkdir -p "$MP/backup"
if ! mkdir "$LOCK" 2>/dev/null; then
  OLDPID=$(cat "$LOCK/pid" 2>/dev/null || echo 0)
  if kill -0 "$OLDPID" 2>/dev/null; then
    echo "backup lain sedang berjalan; dilewati"
    [ -n "${BACKUP_FORCE:-}" ] && exit 5   # diminta orang atau `lab uninstall`: tidak ada backup baru, jadi bukan sukses
    exit 0
  fi
  rm -rf "$LOCK"; mkdir "$LOCK"
fi
echo $$ > "$LOCK/pid"
date +%s > "$HOME/.config/macminiops/backup-attempt" 2>/dev/null || true   # dibaca `lab backup catchup`: slot ini sudah dicoba
# Tanpa `trap EXIT`: bash mengembalikan status 0 dari trap bila skrip mati karena `.` db.env gagal (kegagalan tampak sukses). Kunci yang tertinggal
# karena kegagalan dibersihkan oleh jalan berikutnya (PID-nya sudah mati).

# Selalu disusun di folder kerja; baru masuk lokasi backup setelah lengkap dan checksum-nya jadi. Backup yang berhenti di tengah jalan (database mati,
# listrik padam) tidak boleh terlihat sebagai backup terbaru, menunda jadwal, atau menggeser backup baik lewat retensi.
OUT="$MP/backup/.work/$TS"
find "$MP/backup/.work" -maxdepth 1 -mindepth 1 -type d -mtime +3 -exec rm -rf {} + 2>/dev/null || true
mkdir -p "$OUT"; chmod 700 "$MP/backup" "$OUT"; [ -d "$MP/backup/staging" ] && chmod 700 "$MP/backup/staging"; [ -d "$MP/backup/.work" ] && chmod 700 "$MP/backup/.work"

# Tujuan offsite + kunci publik age (lab backup dest set ...). Berkas terpisah dari backup.conf.
OFFSITE_DIR=""; AGE_RECIPIENT=""
if [ -f "$DEST_CONF" ]; then
  OFFSITE_DIR=$(sed -n 's/^OFFSITE_DIR=\(\/Volumes\/.*\)$/\1/p' "$DEST_CONF" | head -1)
  AGE_RECIPIENT=$(sed -n 's/^AGE_RECIPIENT=\(age1[0-9a-z]*\)$/\1/p' "$DEST_CONF" | head -1)
fi

LAB="$(cd "$(dirname "$0")" && pwd)/lab"
lab_bin() { "$LAB" db active "$1" bin; }
# db.env dari backup lama bisa menyebut mesin yang belum dipasang lagi di Mac ini. Dilewati hanya bila program DAN datanya tidak ada; selain itu wajib di-dump.
have_db() { [ -n "$1" ] || return 1; [ -x "$(lab_bin "$2")$3" ] || [ -d "$("$LAB" db active "$2" datadir)" ]; }
# Mesin database yang belum pernah dipasang (tidak ada kata sandinya di db.env) dilewati dengan pesan. Yang terdaftar WAJIB berhasil di-dump.
if [ -f "$HOME/.config/macminiops/db.env" ]; then set -a; . "$HOME/.config/macminiops/db.env"; set +a; fi
echo "[1/7] PostgreSQL dump"
if have_db "${POSTGRES_PASSWORD:-}" pgsql pg_dumpall; then
PGPASSWORD="$POSTGRES_PASSWORD" "$(lab_bin pgsql)"pg_dumpall --no-role-passwords -h 127.0.0.1 -U dev | gzip > "$OUT/postgres-all.sql.gz"
else echo "  PostgreSQL belum dipasang; tidak ada yang di-dump"; fi

echo "[2/7] MySQL dan MariaDB dump"
if have_db "${MYSQL_ROOT_PASSWORD:-}" mysql mysqldump; then
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" "$(lab_bin mysql)"mysqldump -h127.0.0.1 -P3307 -uroot --all-databases --single-transaction --no-tablespaces --routines --events | gzip > "$OUT/mysql-all.sql.gz"
else echo "  MySQL belum dipasang; tidak ada yang di-dump"; fi
if have_db "${MARIADB_ROOT_PASSWORD:-}" mariadb mariadb-dump; then
  MYSQL_PWD="$MARIADB_ROOT_PASSWORD" "$(lab_bin mariadb)"mariadb-dump -h127.0.0.1 -P3306 -uroot --all-databases --single-transaction --routines --events | gzip > "$OUT/mariadb-all.sql.gz"
else echo "  MariaDB belum dipasang; tidak ada yang di-dump"; fi

echo "[3/7] ~/MacPanel/wwwroot (tanpa node_modules/.venv/build cache, tanpa .env)"
# bagian ini bernama 'developer' demi kompatibilitas arsip lama; isinya MacPanel (situs, server, docs) tanpa folder backup
MPREL="${MP#$HOME/}"
tar -czf "$OUT/developer.tar.gz" -C "$HOME" \
  --exclude='node_modules' --exclude='.venv' --exclude='__pycache__' --exclude='dist' --exclude='.next' \
  --exclude='.env' --exclude='.env.*' --exclude="$MPREL/backup" \
  "$MPREL" Developer 2>/dev/null || [ $? -eq 1 ]

echo "[4/7] Dotfiles"
cd "$HOME"
FILES=""
for f in .zshrc .zprofile .gitconfig .gitignore_global .ssh/config .config/mise/config.toml; do [ -e "$f" ] && FILES="$FILES $f"; done
[ -n "$FILES" ] && tar -czf "$OUT/dotfiles.tar.gz" $FILES
ls "$HOME"/.ssh/*.pub >/dev/null 2>&1 && tar -czf "$OUT/ssh-public-keys.tar.gz" .ssh/*.pub .ssh/authorized_keys 2>/dev/null || true

echo "      Daftar paket, konfigurasi (php.ini, my.cnf, LaunchAgent, worker, cron)"
if "$LAB" restore manifest > "$OUT/manifest.json"; then chmod 600 "$OUT/manifest.json"
else rm -f "$OUT/manifest.json"; echo "peringatan: manifest gagal dibuat; daftar paket TIDAK ada di backup ini"; fi
CFGLIST=$(mktemp "${TMPDIR:-/tmp}/bk-config.XXXXXX")
if "$LAB" restore files plain > "$CFGLIST" && [ -s "$CFGLIST" ]; then
  # -h: isi berkasnya, bukan tautannya (nginx.conf dan dnsmasq.conf bisa berupa symlink ke ~/MacPanel)
  COPYFILE_DISABLE=1 tar -czhf "$OUT/config.tar.gz" -C / -T "$CFGLIST" && chmod 600 "$OUT/config.tar.gz" || { rm -f "$OUT/config.tar.gz"; echo "peringatan: berkas konfigurasi gagal disimpan"; }
fi
rm -f "$CFGLIST"

echo "[5/7] DB panel (snapshot konsisten; kunci enkripsi TOTP ada di Keychain dan SENGAJA tidak ikut)"
PANEL_DB="$HOME/.config/macminiops/panel/panel.db"
if [ -f "$PANEL_DB" ]; then
  sqlite3 "$PANEL_DB" ".backup '$OUT/panel.db'" && chmod 600 "$OUT/panel.db"
  [ "$(sqlite3 "$OUT/panel.db" 'PRAGMA integrity_check;')" = "ok" ] || { echo "snapshot DB panel rusak"; exit 1; }
  sqlite3 "$OUT/panel.db" 'PRAGMA journal_mode=DELETE;' >/dev/null; rm -f "$OUT/panel.db-shm" "$OUT/panel.db-wal"   # snapshot satu berkas, tanpa berkas samping WAL
fi

echo "[6/7] Database aplikasi Docker (postgres dalam container; dilewati bila Docker mati)"
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  for c in $(docker ps --format '{{.Names}}' 2>/dev/null | grep -E -- '-postgres-[0-9]+$' || true); do
    if docker exec "$c" sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' 2>/dev/null | gzip > "$OUT/docker-$c.sql.gz" && [ "$(gzip -dc "$OUT/docker-$c.sql.gz" | wc -c)" -gt 1000 ]; then
      echo "  dump $c OK"
    else
      rm -f "$OUT/docker-$c.sql.gz"; echo "peringatan: dump $c gagal atau kosong"
    fi
  done
else
  echo "  Docker tidak berjalan: database aplikasi Docker TIDAK ikut backup ini"
fi

echo "[7/7] Rahasia terenkripsi (.env situs, data 9Router, db.env) dengan kunci publik age"
if [ -n "$AGE_RECIPIENT" ] && command -v age >/dev/null 2>&1; then
  LIST=$(mktemp "${TMPDIR:-/tmp}/bk-secrets.XXXXXX")
  # db.env, redis.env, kredensial proyek, koneksi proxy
  SECRET_FILES=$("$LAB" restore files secret) || { echo "peringatan: daftar kredensial tidak lengkap; hanya db.env yang ikut"; SECRET_FILES=".config/macminiops/db.env"; }
  ( cd "$HOME"
    find "$MPREL/wwwroot" -maxdepth 3 \( -name node_modules -o -name vendor -o -name .git \) -prune -o -type f \( -name '.env' -o -name '.env.*' \) ! -name '*.example' ! -name '*.bak*' -print
    printf '%s\n' "$SECRET_FILES" | while read -r f; do [ -f "$f" ] && echo "$f"; done
    [ -d .9router ] && find .9router -type f ! -path '.9router/logs/*' ! -path '.9router/runtime/*' ! -path '.9router/backups/*' -print
  ) > "$LIST" 2>/dev/null || true
  if [ -s "$LIST" ]; then
    tar -czf - -C "$HOME" -T "$LIST" 2>/dev/null | age -r "$AGE_RECIPIENT" > "$OUT/secrets.tar.gz.age" && chmod 600 "$OUT/secrets.tar.gz.age" \
      && echo "  secrets.tar.gz.age OK ($(wc -l < "$LIST" | tr -d ' ') berkas; hanya pemegang kunci privat age yang bisa membuka)" \
      || { rm -f "$OUT/secrets.tar.gz.age"; echo "peringatan: enkripsi rahasia gagal"; }
  fi
  rm -f "$LIST"
else
  echo "  DILEWATI: kunci publik age belum diatur (lab backup dest set --age-recipient age1...). Rahasia tidak ikut backup."
fi

# Checksum + validasi arsip
( cd "$OUT" && shasum -a 256 * > SHA256SUMS && for f in *.gz; do gzip -t "$f"; done )
if [ -z "$BACKUP_DIR" ]; then
  mkdir -p "$ROOTDIR"; chmod 700 "$ROOTDIR"
  mv "$OUT" "$ROOTDIR/$TS"; OUT="$ROOTDIR/$TS"
fi
echo "OK: $OUT"; du -sh "$OUT"

# Lokasi eksternal: salin ke disk, verifikasi checksum. Gagal = peringatan keras (folder kerja dipertahankan 3 hari untuk dicoba lagi).
if [ -n "$BACKUP_DIR" ]; then
  failloc() { printf '{"ok":false,"loc":"%s","at":%s,"error":"%s"}\n' "$BACKUP_DIR" "$(date +%s)" "$1" > "$LASTJSON"; chmod 600 "$LASTJSON"; echo "PERINGATAN LOKASI BACKUP: $1 (salinan kerja: $OUT)"; rm -rf "$ROOTDIR/$TS" "$LOCK"; exit 4; }
  mkdir -p "$ROOTDIR/$TS" 2>/dev/null || failloc "tidak bisa menulis ke $BACKUP_DIR"
  # rsync bawaan macOS (openrsync) tidak mengenal --chmod dan menyalin izin sumber apa adanya (umask diabaikan), jadi izin dipersempit sesudah salin.
  # Berlaku di APFS/HFS+; exFAT/FAT/NTFS tidak punya izin berkas (chmod gagal diam-diam, panel sudah memperingatkan).
  rsync -rt "$OUT/" "$ROOTDIR/$TS/" 2>/dev/null || failloc "rsync gagal"
  chmod -R go-rwx "$ROOTDIR/$TS" 2>/dev/null || true
  ( cd "$ROOTDIR/$TS" && shasum -a 256 -c SHA256SUMS >/dev/null 2>&1 ) || failloc "verifikasi checksum di lokasi gagal"
  rm -rf "$OUT"
  echo "OK lokasi: $ROOTDIR/$TS (checksum terverifikasi)"
fi
printf '{"ok":true,"loc":"%s","name":"%s","at":%s}\n' "${BACKUP_DIR:-internal}" "$TS" "$(date +%s)" > "$LASTJSON"; chmod 600 "$LASTJSON"

# Retensi di lokasi aktif
"$MP/server/scripts/lab" backup prune --auto || echo "peringatan: pembersihan otomatis gagal"
"$MP/server/scripts/lab" backup list >/dev/null 2>&1 || true   # segarkan katalog

# Offsite: salin ke disk eksternal lalu verifikasi checksum. Gagal = peringatan keras, bukan diam-diam.
LAST="$HOME/.config/macminiops/offsite-last.json"
if [ -n "$OFFSITE_DIR" ] && [ -z "$BACKUP_DIR" ]; then   # salinan offsite lama hanya bila lokasi aktif = internal (satu lokasi: dimatikan saat lokasi dipilih)
  VOL="/Volumes/$(echo "${OFFSITE_DIR#/Volumes/}" | cut -d/ -f1)"
  fail_off() { printf '{"ok":false,"dir":"%s","at":%s,"error":"%s"}\n' "$OFFSITE_DIR" "$(date +%s)" "$1" > "$LAST"; echo "PERINGATAN OFFSITE: $1"; }
  if ! mount | grep -qF " on $VOL ("; then fail_off "disk $VOL tidak terpasang"
  elif ! mkdir -p "$OFFSITE_DIR/macmini-backup/$TS" 2>/dev/null; then fail_off "tidak bisa menulis ke $OFFSITE_DIR"
  elif ! rsync -rt "$OUT/" "$OFFSITE_DIR/macmini-backup/$TS/" 2>/dev/null; then fail_off "rsync gagal"
  elif ! ( cd "$OFFSITE_DIR/macmini-backup/$TS" && shasum -a 256 -c SHA256SUMS >/dev/null 2>&1 ); then fail_off "verifikasi checksum salinan offsite gagal"
  else
    printf '{"ok":true,"name":"%s","dir":"%s","at":%s}\n' "$TS" "$OFFSITE_DIR" "$(date +%s)" > "$LAST"; chmod 600 "$LAST"
    echo "OK offsite: $OFFSITE_DIR/macmini-backup/$TS (checksum terverifikasi)"
    # retensi offsite: sama dengan KEEP lokal
    ls -1d "$OFFSITE_DIR"/macmini-backup/20??????-?????? 2>/dev/null | sort -r | awk -v k="$KEEP" 'NR>k' | while read -r old; do rm -rf -- "$old"; done
  fi
elif [ -z "$BACKUP_DIR" ]; then
  echo "lokasi backup = disk internal; salinan hanya di disk ini (pilih disk eksternal di Backup > Lokasi backup)."
fi

# DEST (isi nanti, jangan simpan kredensial di skrip):
#   disk eksternal : rsync -a "$OUT/" /Volumes/<NAMA>/macmini-backup/$TS/
#   cloud (restic) : restic -r <repo> backup "$OUT"

rm -rf "$LOCK"
