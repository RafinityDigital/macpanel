#!/bin/bash
MP="${MACPANEL_HOME:-$HOME/MacPanel}"
# Staging backup: ~/MacPanel/wwwroot + DB dumps + dotfiles -> ~/MacPanel/backup/staging/<timestamp>/
# Not a real backup while it stays on the same disk: choose an external disk in the panel (Backup > Backup location), see DEST_CONF below.
# Private SSH keys are left out ON PURPOSE. DB passwords are not printed to the log.
set -euo pipefail
export PATH=/opt/homebrew/bin:$PATH
TS=$(date +%Y%m%d-%H%M%S); T0=$(date +%s)
KEEP=7
KEEP_UPDATES=2   # the same as in backuploc.py
CONF="$HOME/.config/macminiops/backup.conf"
# The ACTIVE backup location (one location): BACKUP_DIR in backup-dest.conf; empty = internal disk. External disk: <BACKUP_DIR>/macmini-backup/<TS>.
DEST_CONF="$HOME/.config/macminiops/backup-dest.conf"
BACKUP_DIR=""
if [ -f "$DEST_CONF" ]; then BACKUP_DIR=$(sed -n 's/^BACKUP_DIR=\(\/Volumes\/.*\)$/\1/p' "$DEST_CONF" | head -1); fi
LASTJSON="$HOME/.config/macminiops/backup-last.json"
# A failed run must not hide that there is a good backup: automatic updates go by the last one that worked.
GOODJSON="$HOME/.config/macminiops/backup-good.json"
# `macpanel update apply` asks for a backup with BACKUP_PURPOSE=update. It has its mark in its own manifest, takes no turn of the schedule, and has a retention of
# its own, so that a few updates in a row do not push out the ordinary backups.
PURPOSE=""
[ -n "${BACKUP_FORCE:-}" ] && [ "${BACKUP_PURPOSE:-}" = update ] && PURPOSE=update
for_update() { grep -q '"purpose": *"update"' "$1/manifest.json" 2>/dev/null; }
keep_good() { if grep -q '^{"ok":true' "$LASTJSON" 2>/dev/null; then cp -p "$LASTJSON" "$GOODJSON"; fi; }
if [ -n "$BACKUP_DIR" ]; then
  ROOTDIR="$BACKUP_DIR/macmini-backup"
  VOLX="/Volumes/$(echo "${BACKUP_DIR#/Volumes/}" | cut -d/ -f1)"
  # A disk name is not an identity: many disks are called "Untitled" or "NO NAME". The macmini-backup folder is created when the location is chosen, so a disk
  # with the same name but without that folder is not that disk, and must not receive a copy of the sites and databases.
  WHY=""
  if ! grep -qF " on $VOLX (" <<<"$(mount)" || [ ! -d "$BACKUP_DIR" ]; then WHY=lepas
  elif [ ! -d "$ROOTDIR" ]; then WHY=lain; fi
  if [ -n "$WHY" ]; then
    # triggered because another disk was plugged in: stay silent. Schedule/manual: record it and report it.
    [ -n "${BACKUP_ON_MOUNT:-}" ] && exit 0
    keep_good
    printf '{"ok":false,"loc":"%s","at":%s,"error":"lokasi tidak ditemukan"}\n' "$BACKUP_DIR" "$(date +%s)" > "$LASTJSON"; chmod 600 "$LASTJSON"
    if [ "$WHY" = lepas ]; then echo "PERINGATAN: lokasi backup $BACKUP_DIR tidak ditemukan (disk dicabut?). Backup dilewati; berjalan otomatis saat disk dicolok."
    else echo "PERINGATAN: lokasi backup $BACKUP_DIR bukan disk yang dipilih: folder macmini-backup tidak ada di sana. Backup dilewati. Bila disk ini memang untuk backup, pilih lagi di Backup > Lokasi backup."; fi
    [ -n "${BACKUP_FORCE:-}" ] && exit 6   # not 3: 3 means that there is a backup, but a partial one (ExitPartial)
    exit 0
  fi
else
  ROOTDIR="$MP/backup/staging"
  [ -n "${BACKUP_ON_MOUNT:-}" ] && exit 0   # the trigger on plugging in a disk is only for external locations
fi
# The folder exists but its contents are refused: a macOS permission. The script used to stop here without a message.
if [ -d "$ROOTDIR" ] && ! ls "$ROOTDIR" >/dev/null 2>&1; then
  keep_good
  printf '{"ok":false,"loc":"%s","at":%s,"error":"macOS menolak akses ke lokasi backup"}\n' "$BACKUP_DIR" "$(date +%s)" > "$LASTJSON"; chmod 600 "$LASTJSON"
  echo "GAGAL: macOS menolak akses ke $ROOTDIR. Jalankan backup dari panel, atau perbaiki jadwalnya: macpanel setup upgrade"
  exit 4
fi
if [ -f "$CONF" ]; then K=$(sed -n 's/^KEEP=\([0-9]\{1,3\}\)$/\1/p' "$CONF" | head -1); [ -n "$K" ] && [ "$K" -ge 1 ] && KEEP=$K; fi
# Automatic schedule (not a manual `macpanel backup run`, which sends BACKUP_FORCE=1): respect ENABLED and EVERY_DAYS
if [ -z "${BACKUP_FORCE:-}" ]; then
  EN=""; EV=""
  if [ -f "$CONF" ]; then
    EN=$(sed -n 's/^ENABLED=\([01]\)$/\1/p' "$CONF" | head -1); EV=$(sed -n 's/^EVERY_DAYS=\([0-9]\{1,2\}\)$/\1/p' "$CONF" | head -1)
  fi
  [ "${EN:-1}" = 0 ] && { echo "backup otomatis dimatikan; dilewati"; exit 0; }
  # "disk plugged in" mode (BACKUP_ON_MOUNT): only when a backup is really due, so plugging in the disk does not trigger a backup every time
  if [ "${EV:-1}" -gt 1 ] 2>/dev/null || [ -n "${BACKUP_ON_MOUNT:-}" ]; then
    EV=${EV:-1}
    # Age from the folder name (start time). A folder's modification time changes when Finder opens it (.DS_Store), and a backup that took long looks newer
    LAST=""   # no backup yet = the first backup, not a failure
    while read -r d; do for_update "$d" || { LAST=$d; break; }; done < <(ls -1d "$ROOTDIR"/20??????-?????? 2>/dev/null | sort -r)
    AT=$(date -j -f %Y%m%d-%H%M%S "${LAST##*/}" +%s 2>/dev/null || echo 0)
    if [ $(( $(date +%s) - AT )) -lt $(( EV * 86400 - 7200 )) ]; then echo "backup terakhir kurang dari $EV hari; dilewati"; exit 0; fi
  fi
fi

# Lock: the 02:30 schedule and the disk-plugged-in trigger must not run at the same time
LOCK="$MP/backup/.lock"
mkdir -p "$MP/backup"
# The lock holder is judged by its pid AND its command: pid numbers are reused by other processes (above all after a reboot), and a lock without a pid (disk
# full or a power cut right after mkdir) used to be read as pid 0, which is always "alive", so backups stopped forever without a message.
lock_live() {
  [ -s "$LOCK/pid" ] || sleep 1   # its owner may have just run mkdir and not written the pid yet
  local p; p=$(cat "$LOCK/pid" 2>/dev/null) || return 1
  case "$p" in ''|*[!0-9]*) return 1;; esac
  grep -q 'backup\.sh' <<<"$(ps -ww -o command= -p "$p" 2>/dev/null)"
}
if ! mkdir "$LOCK" 2>/dev/null; then
  # The schedule waits for a backup that is being made for an update: that one does not take its place, and the next turn may be days away.
  while [ -z "${BACKUP_FORCE:-}" ] && [ -f "$LOCK/update" ] && lock_live; do sleep 5; done
  if lock_live; then
    echo "backup lain sedang berjalan; dilewati"
    [ -n "${BACKUP_FORCE:-}" ] && exit 5   # asked for by a person or `macpanel uninstall`: there is no new backup, so this is not a success
    exit 0
  fi
  rm -rf "$LOCK"; mkdir "$LOCK"
fi
echo $$ > "$LOCK/pid"
if [ -n "$PURPOSE" ]; then : > "$LOCK/update"
else date +%s > "$HOME/.config/macminiops/backup-attempt" 2>/dev/null || true; fi   # read by `macpanel backup catchup`: this slot has been tried
# No `trap EXIT`: bash returns status 0 from the trap when the script dies because `.` db.env failed (a failure looks like a success). A lock left behind by a
# failure is cleaned up by the next run (its PID is dead).

# Always built in the work folder; it moves to the backup location only when it is complete and has its checksum. A backup that stops halfway (database down,
# power cut) must not show up as the latest backup, delay the schedule, or push out a good backup through retention.
OUT="$MP/backup/.work/$TS"
find "$MP/backup/.work" -maxdepth 1 -mindepth 1 -type d -mtime +3 -exec rm -rf {} + 2>/dev/null || true
mkdir -p "$OUT"; chmod 700 "$MP/backup" "$OUT"; [ -d "$MP/backup/staging" ] && chmod 700 "$MP/backup/staging"; [ -d "$MP/backup/.work" ] && chmod 700 "$MP/backup/.work"

# Offsite destination + age public key (macpanel backup dest set ...). A file separate from backup.conf.
OFFSITE_DIR=""; AGE_RECIPIENT=""
if [ -f "$DEST_CONF" ]; then
  OFFSITE_DIR=$(sed -n 's/^OFFSITE_DIR=\(\/Volumes\/.*\)$/\1/p' "$DEST_CONF" | head -1)
  AGE_RECIPIENT=$(sed -n 's/^AGE_RECIPIENT=\(age1[0-9a-z]*\)$/\1/p' "$DEST_CONF" | head -1)
fi

LAB="$(cd "$(dirname "$0")" && pwd)/macpanel"; [ -e "$LAB" ] || LAB="${LAB%/*}/lab"   # this script can be newer than that link, for a moment during an update from 1.9.x
lab_bin() { "$LAB" db active "$1" bin; }
# db.env from an old backup can name an engine that has not been reinstalled on this Mac yet. It is skipped only when the program AND its data are missing;
# otherwise it must be tried, also when `macpanel` cannot answer: "unknown" is not "not installed".
have_db() {
  [ -n "$1" ] || return 1
  local bin data
  bin=$(lab_bin "$2") && data=$("$LAB" db active "$2" datadir) || return 0
  [ -x "$bin$3" ] || [ -d "$data" ]
}
# A database engine that was never installed (no password for it in db.env) is skipped with a message. One that is registered but cannot be dumped (stopped,
# broken, its program gone) does not cancel the sites and the other databases: it is recorded in the manifest and this backup becomes partial (exit code 3).
if [ -f "$HOME/.config/macminiops/db.env" ]; then set -a; . "$HOME/.config/macminiops/db.env"; set +a; fi
SKIPPED=""; SKIPJSON=""; NAMES=""
skip_db() {   # id, name, dump file
  rm -f "$OUT/$3"   # a half-finished dump looks like a copy that can be restored
  SKIPPED="${SKIPPED:+$SKIPPED,}$1"; SKIPJSON="${SKIPJSON:+$SKIPJSON,}\"$1\""; NAMES="${NAMES:+$NAMES, }$2"
  echo "PERINGATAN: $2 tidak bisa di-dump, jadi tidak ikut backup ini. Backup terakhir yang memuatnya tidak akan dihapus"
}
# Test copies of sites (macpanel preview) stay out: they can be made again, and they hold the data of customers. When their record cannot be read they all go
# in: a backup with too much is better than one that misses a site. Exit code 2 = a `macpanel` that does not know them yet.
COPYPRUNE=(); PGDBS=(); MARIADBS=(); MYDBS=(--all-databases); MYCOPIES=""; RC=0
COPIES=$("$LAB" preview _skip paths 2>/dev/null) || RC=$?
if [ "$RC" -eq 0 ]; then
  while IFS= read -r p; do [ -z "$p" ] || COPYPRUNE+=(-o -path "${p#"$HOME"/}"); done <<<"$COPIES"
  while IFS= read -r n; do [ -z "$n" ] || PGDBS+=("--exclude-database=$n"); done <<<"$("$LAB" preview _skip pgsql)"
  while IFS= read -r n; do [ -z "$n" ] || MARIADBS+=("--ignore-database=$n"); done <<<"$("$LAB" preview _skip mariadb)"
  MYCOPIES=$("$LAB" preview _skip mysql) || MYCOPIES=""
elif [ "$RC" -ne 2 ]; then echo "peringatan: catatan salinan uji tidak terbaca, jadi salinan itu ikut backup ini"; fi
echo "[1/7] PostgreSQL dump"
if have_db "${POSTGRES_PASSWORD:-}" pgsql pg_dumpall; then
PGPASSWORD="$POSTGRES_PASSWORD" "$(lab_bin pgsql)"pg_dumpall --no-role-passwords -h 127.0.0.1 -U dev ${PGDBS[@]+"${PGDBS[@]}"} | gzip > "$OUT/postgres-all.sql.gz" || skip_db pgsql PostgreSQL postgres-all.sql.gz
else echo "  PostgreSQL belum dipasang; tidak ada yang di-dump"; fi

echo "[2/7] MySQL dan MariaDB dump"
if have_db "${MYSQL_ROOT_PASSWORD:-}" mysql mysqldump; then
if [ -n "$MYCOPIES" ] && ALL=$(MYSQL_PWD="$MYSQL_ROOT_PASSWORD" "$(lab_bin mysql)"mysql -h127.0.0.1 -P3307 -uroot -rN -e 'SHOW DATABASES') && [ -n "$ALL" ]; then
  MYDBS=(--databases)   # mysqldump cannot leave one out, so it gets the names of all others
  while IFS= read -r n; do MYDBS+=("$n"); done < <(grep -vxE 'information_schema|performance_schema|sys' <<<"$ALL" | grep -vxF -- "$MYCOPIES")
fi
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" "$(lab_bin mysql)"mysqldump -h127.0.0.1 -P3307 -uroot --single-transaction --no-tablespaces --routines --events "${MYDBS[@]}" | gzip > "$OUT/mysql-all.sql.gz" || skip_db mysql MySQL mysql-all.sql.gz
else echo "  MySQL belum dipasang; tidak ada yang di-dump"; fi
if have_db "${MARIADB_ROOT_PASSWORD:-}" mariadb mariadb-dump; then
  MYSQL_PWD="$MARIADB_ROOT_PASSWORD" "$(lab_bin mariadb)"mariadb-dump -h127.0.0.1 -P3306 -uroot --all-databases ${MARIADBS[@]+"${MARIADBS[@]}"} --single-transaction --routines --events | gzip > "$OUT/mariadb-all.sql.gz" || skip_db mariadb MariaDB mariadb-all.sql.gz
else echo "  MariaDB belum dipasang; tidak ada yang di-dump"; fi

echo "[3/7] ~/MacPanel/wwwroot (tanpa node_modules/.venv/build cache, tanpa .env)"
UNREAD=0
# Archive to $1 all paths (separated by NUL) in the list file $2, relative to HOME. The paths are given one by one (-n): when bsdtar walks the folders itself,
# it STOPS at the first file it cannot open, so one locked file drops every site after it from the archive. What cannot be read is named with its path ($3 =
# errors from find: locked folders); files that disappear while they are read (sessions, cache) and macOS metadata are not.
pack() {
  local err miss; err=$(mktemp "${TMPDIR:-/tmp}/bk-tar.XXXXXX")
  tar -czf "$1" -C "$HOME" -n --null -T "$2" 2>"$err" || [ $? -eq 1 ] || return 1
  if grep -qE 'Write error|No space left' "$err"; then echo "GAGAL: disk penuh saat menyusun backup"; return 1; fi
  miss=$(cat "$3" "$err" | grep -vE 'Error exit delayed|extended attributes|Removing leading|No such file or directory' | sed -E "s/^(find|tar): //; s/^Can't open [\`'](.*)':/\1:/" | sort -u || true)
  rm -f "$err"
  if [ -n "$miss" ]; then
    local n; n=$(wc -l <<<"$miss" | tr -d ' '); UNREAD=$((UNREAD + n))
    echo "peringatan: $n berkas atau folder tidak terbaca dan TIDAK ikut backup ini:"; head -5 <<<"$miss" | sed 's/^/  /'
  fi
}
# this part is called 'developer' for compatibility with old archives; it holds MacPanel (sites, server, docs) without the backup folder
MPREL="${MP#$HOME/}"
SRC=("$MPREL"); [ -d "$HOME/Developer" ] && SRC+=(Developer)
ITEMS=$(mktemp "${TMPDIR:-/tmp}/bk-items.XXXXXX"); FINDERR=$(mktemp "${TMPDIR:-/tmp}/bk-find.XXXXXX")
# dist and .next are build output only when a package.json with a build script is next to them. Otherwise they are the CONTENT of the site: a static site, the
# public/dist of an admin template, a copied library. .env holds secrets and goes only into the encrypted archive (step 7); .env.example is not a secret and can
# only be saved here.
# guard/lists holds downloaded lists of bad addresses: they are old by the time of a restore, and the panel downloads them again.
# shellcheck disable=SC2016
items() { ( cd "$HOME" && find "$@" \( -name node_modules -o -name .venv -o -name __pycache__ -o -name .env -o -name '.env.*' ! -name .env.example -o -path "$MPREL/backup" -o -path "$MPREL/server/nginx/guard/lists" ${COPYPRUNE[@]+"${COPYPRUNE[@]}"} \) -prune \
  -o -type d \( -name dist -o -name .next \) -exec sh -c 'grep -qE "\"build\"[[:space:]]*:" "$(dirname "$1")/package.json" 2>/dev/null' _ {} \; -prune \
  -o ! -type s -print0 2>"$FINDERR" || true ) > "$ITEMS"; }
items "${SRC[@]}"
pack "$OUT/developer.tar.gz" "$ITEMS" "$FINDERR" || exit 1

# Folders chosen in Backup > Extra folders, by the same rules, in an archive of their own. One that is gone does not stop the backup, but it is said out loud.
FOLDERS=(); LIST=$("$LAB" backup folders paths) || { LIST=""; UNREAD=$((UNREAD + 1)); echo "peringatan: daftar folder tambahan tidak terbaca, jadi folder itu TIDAK ikut backup ini"; }
while IFS= read -r f; do
  [ -n "$f" ] || continue
  if [ -d "$HOME/$f" ] && [ ! -L "$HOME/$f" ]; then FOLDERS+=("$f")
  else UNREAD=$((UNREAD + 1)); echo "peringatan: folder tambahan ~/$f tidak ditemukan, jadi TIDAK ikut backup ini"; fi
done <<<"$LIST"
if [ ${#FOLDERS[@]} -gt 0 ]; then
  echo "      Folder tambahan: ${#FOLDERS[@]}"
  items "${FOLDERS[@]}"
  pack "$OUT/folders.tar.gz" "$ITEMS" "$FINDERR" || exit 1
fi

echo "[4/7] Dotfiles"
cd "$HOME"
FILES=""
for f in .zshrc .zprofile .gitconfig .gitignore_global .ssh/config .config/mise/config.toml; do [ -e "$f" ] && FILES="$FILES $f"; done
[ -n "$FILES" ] && tar -czf "$OUT/dotfiles.tar.gz" $FILES
ls "$HOME"/.ssh/*.pub >/dev/null 2>&1 && tar -czf "$OUT/ssh-public-keys.tar.gz" .ssh/*.pub .ssh/authorized_keys 2>/dev/null || true

echo "      Daftar paket, konfigurasi (php.ini, my.cnf, LaunchAgent, worker, cron)"
CFGLIST=$(mktemp "${TMPDIR:-/tmp}/bk-config.XXXXXX")
if "$LAB" restore files plain > "$CFGLIST" && [ -s "$CFGLIST" ]; then
  # -h: the contents of the file, not the link (nginx.conf and dnsmasq.conf can be symlinks into ~/MacPanel)
  COPYFILE_DISABLE=1 tar -czhf "$OUT/config.tar.gz" -C / -T "$CFGLIST" && chmod 600 "$OUT/config.tar.gz" || { rm -f "$OUT/config.tar.gz"; echo "peringatan: berkas konfigurasi gagal disimpan"; }
fi
rm -f "$CFGLIST"

echo "[5/7] DB panel (snapshot konsisten; kunci enkripsi TOTP ada di Keychain dan SENGAJA tidak ikut)"
PANEL_DB="$HOME/.config/macminiops/panel/panel.db"
if [ -f "$PANEL_DB" ]; then
  sqlite3 "$PANEL_DB" ".backup '$OUT/panel.db'" && chmod 600 "$OUT/panel.db"
  [ "$(sqlite3 "$OUT/panel.db" 'PRAGMA integrity_check;')" = "ok" ] || { echo "snapshot DB panel rusak"; exit 1; }
  sqlite3 "$OUT/panel.db" 'PRAGMA journal_mode=DELETE;' >/dev/null; rm -f "$OUT/panel.db-shm" "$OUT/panel.db-wal"   # one-file snapshot, without WAL side files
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
# A missing dump only matters when the data may be newer than the last backup that has it: Docker is often off on purpose.
APPS=$("$LAB" backup docker-missing "$OUT") || { APPS=""; echo "peringatan: database aplikasi Docker tidak bisa diperiksa"; }
for a in $APPS; do skip_db "docker:$a" "$a (Docker)" "docker-$a.none"; done

MANIFEST=(restore manifest); [ -n "$SKIPPED" ] && MANIFEST+=(--skipped "$SKIPPED")   # the backup list, the restore and the alerts read it from there
[ -n "$PURPOSE" ] && MANIFEST+=(--purpose "$PURPOSE")
if "$LAB" "${MANIFEST[@]}" > "$OUT/manifest.json"; then chmod 600 "$OUT/manifest.json"
else rm -f "$OUT/manifest.json"; echo "peringatan: manifest gagal dibuat; daftar paket TIDAK ada di backup ini"; fi

echo "[7/7] Rahasia terenkripsi (.env situs, data 9Router, db.env) dengan kunci publik age"
if [ -n "$AGE_RECIPIENT" ] && command -v age >/dev/null 2>&1; then
  # db.env, redis.env, project credentials, proxy connections
  SECRET_FILES=$("$LAB" restore files secret) || { echo "peringatan: daftar kredensial tidak lengkap; hanya db.env yang ikut"; SECRET_FILES=".config/macminiops/db.env"; }
  ( cd "$HOME"
    find "$MPREL/wwwroot" ${FOLDERS[@]+"${FOLDERS[@]}"} \( -name node_modules -o -name vendor -o -name .git -o -name .venv ${COPYPRUNE[@]+"${COPYPRUNE[@]}"} \) -prune -o -type f \( -name '.env' -o -name '.env.*' \) ! -name '*.example' ! -name '*.bak*' -print0
    printf '%s\n' "$SECRET_FILES" | while read -r f; do [ -f "$f" ] && printf '%s\0' "$f"; done
    [ -d .9router ] && find .9router -type f ! -path '.9router/logs/*' ! -path '.9router/runtime/*' ! -path '.9router/backups/*' -print0
  ) > "$ITEMS" 2>/dev/null || true
  : > "$FINDERR"
  if [ -s "$ITEMS" ]; then
    # through a named pipe: the contents never touch the disk unencrypted
    PIPE="$OUT/.secrets"; mkfifo -m 600 "$PIPE"
    age -r "$AGE_RECIPIENT" < "$PIPE" > "$OUT/secrets.tar.gz.age" & AGEPID=$!
    PACKED=0; pack "$PIPE" "$ITEMS" "$FINDERR" || PACKED=$?
    if wait "$AGEPID" && [ "$PACKED" -eq 0 ]; then
      chmod 600 "$OUT/secrets.tar.gz.age"
      echo "  secrets.tar.gz.age OK ($(tr -dc '\0' < "$ITEMS" | wc -c | tr -d ' ') berkas; hanya pemegang kunci privat age yang bisa membuka)"
    else
      rm -f "$OUT/secrets.tar.gz.age"; echo "peringatan: enkripsi rahasia gagal"
    fi
    rm -f "$PIPE"
  fi
elif [ -n "$AGE_RECIPIENT" ]; then
  echo "PERINGATAN: program age belum terpasang, jadi rahasia tidak ikut backup ini. Pasang dari Backup > Rahasia di backup"
else
  echo "  DILEWATI: kunci publik age belum diatur, jadi rahasia tidak ikut backup. Atur dari Backup > Rahasia di backup"
fi

rm -f "$ITEMS" "$FINDERR"

# Checksums + validation of the archives
( cd "$OUT" && rm -f SHA256SUMS && shasum -a 256 * > SHA256SUMS && for f in *.gz; do gzip -t "$f"; done )
if [ -z "$BACKUP_DIR" ]; then
  mkdir -p "$ROOTDIR"; chmod 700 "$ROOTDIR"
  mv "$OUT" "$ROOTDIR/$TS"; OUT="$ROOTDIR/$TS"
fi
echo "OK: $OUT"; du -sh "$OUT"

# Copy $OUT to $1/$TS through a temporary name. An unplugged disk or a power cut in the middle of copying must not leave a folder that looks like a backup: it
# would delay the schedule, push out a good backup through retention, and be protected as "the latest". On failure the reason is in COPYERR.
COPYERR=""
copy_out() {
  local part="$1/.partial-$TS"
  mkdir -p "$part" 2>/dev/null || { COPYERR="tidak bisa menulis ke ${1%/macmini-backup}"; return 1; }
  find "$1" -maxdepth 1 -type d -name '.partial-*' ! -name ".partial-$TS" -exec rm -rf {} + 2>/dev/null || true   # leftovers of interrupted copies
  # The rsync of macOS (openrsync) does not know --chmod and copies the source permissions as they are (umask is ignored), so they are narrowed after the copy.
  # Works on APFS/HFS+; exFAT/FAT/NTFS have no file permissions (chmod fails silently, the panel has already warned about that).
  if ! rsync -rt "$OUT/" "$part/" 2>/dev/null; then COPYERR="rsync gagal"; rm -rf "$part"; return 1; fi
  chmod -R go-rwx "$part" 2>/dev/null || true
  if ! ( cd "$part" && shasum -a 256 -c SHA256SUMS >/dev/null 2>&1 ); then COPYERR="verifikasi checksum di lokasi gagal"; rm -rf "$part"; return 1; fi
  mv "$part" "$1/$TS" 2>/dev/null || { COPYERR="tidak bisa menulis ke ${1%/macmini-backup}"; rm -rf "$part"; return 1; }
}

# External location: copy to the disk, verify the checksums. Failure = a loud warning (the work folder is kept for 3 days to try again).
if [ -n "$BACKUP_DIR" ]; then
  if ! copy_out "$ROOTDIR"; then
    keep_good
    printf '{"ok":false,"loc":"%s","at":%s,"error":"%s"}\n' "$BACKUP_DIR" "$(date +%s)" "$COPYERR" > "$LASTJSON"; chmod 600 "$LASTJSON"
    echo "PERINGATAN LOKASI BACKUP: $COPYERR (salinan kerja: $OUT)"; rm -rf "$LOCK"; exit 4
  fi
  rm -rf "$OUT"
  echo "OK lokasi: $ROOTDIR/$TS (checksum terverifikasi)"
fi
printf '{"ok":true,"loc":"%s","name":"%s","started":%s,"at":%s,"unread":%s,"skipped":[%s],"purpose":"%s"}\n' "${BACKUP_DIR:-internal}" "$TS" "$T0" "$(date +%s)" "$UNREAD" "$SKIPJSON" "$PURPOSE" > "$LASTJSON"; chmod 600 "$LASTJSON"

# Retention in the active location
"$LAB" backup prune --auto || echo "peringatan: pembersihan otomatis gagal"
"$LAB" backup list >/dev/null 2>&1 || true   # refresh the catalog
[ ${#FOLDERS[@]} -eq 0 ] || "$LAB" backup folders measure >/dev/null 2>&1 || true

# Offsite: copy to the external disk, then verify the checksums. Failure = a loud warning, not silence.
LAST="$HOME/.config/macminiops/offsite-last.json"
if [ -n "$OFFSITE_DIR" ] && [ -z "$BACKUP_DIR" ]; then   # old offsite copy only if the active location = internal (one location: off when a location is chosen)
  VOL="/Volumes/$(echo "${OFFSITE_DIR#/Volumes/}" | cut -d/ -f1)"
  fail_off() { printf '{"ok":false,"dir":"%s","at":%s,"error":"%s"}\n' "$OFFSITE_DIR" "$(date +%s)" "$1" > "$LAST"; echo "PERINGATAN OFFSITE: $1"; }
  if ! grep -qF " on $VOL (" <<<"$(mount)"; then fail_off "disk $VOL tidak terpasang"
  elif [ ! -d "$OFFSITE_DIR/macmini-backup" ]; then fail_off "folder macmini-backup tidak ada di $OFFSITE_DIR, jadi ini mungkin disk lain yang bernama sama. Bila disk ini benar: macpanel backup dest set --dir"
  elif ! copy_out "$OFFSITE_DIR/macmini-backup"; then fail_off "$COPYERR"
  else
    printf '{"ok":true,"name":"%s","dir":"%s","at":%s}\n' "$TS" "$OFFSITE_DIR" "$(date +%s)" > "$LAST"; chmod 600 "$LAST"
    echo "OK offsite: $OFFSITE_DIR/macmini-backup/$TS (checksum terverifikasi)"
    # offsite retention: the same numbers as in the active location, and the last copy that still holds the dump of an engine is not deleted
    SEEN=" "; NTH=0; NUP=0
    while read -r old; do
      if for_update "$old"; then NUP=$((NUP + 1)); OVER=$((NUP > KEEP_UPDATES)); else NTH=$((NTH + 1)); OVER=$((NTH > KEEP)); fi
      ONLY=""
      for f in "$old"/{postgres,mysql,mariadb}-all.sql.gz "$old"/docker-*.sql.gz; do
        [ -f "$f" ] || continue
        case "$SEEN" in *" ${f##*/} "*) ;; *) SEEN="$SEEN${f##*/} "; ONLY=1 ;; esac
      done
      if [ "$OVER" = 1 ] && [ -z "$ONLY" ]; then rm -rf -- "$old"; fi
    done < <(ls -1d "$OFFSITE_DIR"/macmini-backup/20??????-?????? 2>/dev/null | sort -r)
  fi
elif [ -z "$BACKUP_DIR" ]; then
  echo "lokasi backup = disk internal; salinan hanya di disk ini (pilih disk eksternal di Backup > Lokasi backup)."
fi

rm -rf "$LOCK"
# Now and then a scheduled backup is also restored for real, in a temporary place. Its result has a place of its own in the panel and does not change this one.
[ -n "${BACKUP_FORCE:-}" ] || "$LAB" restore drill --auto || true
if [ -n "$SKIPPED" ]; then
  echo "SEBAGIAN BERHASIL. Backup ini tidak memuat $NAMES. Nyalakan dari halaman Aplikasi, atau Docker untuk yang bertanda (Docker), lalu jalankan backup lagi"
  exit 3
fi
