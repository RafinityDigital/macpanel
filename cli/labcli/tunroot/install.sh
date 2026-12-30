#!/bin/bash
# MacPanel, "All apps" mode: installation. Read it first, then run:
#   sudo /bin/bash <this file>
#
# What it does:
#   1. copies mihomo @VERSION@ (from Homebrew on this Mac, or Homebrew's official package when that one differs) to a folder owned by root, and
#      ONLY accepts it when its SHA-256 fingerprint is the one written below;
#   2. writes three root scripts whose content is in this file: tun.sh (supervisor), stop.sh (emergency stop), remove.sh (delete);
#   3. registers the LaunchDaemon @LABEL@.
# What it does NOT do: turn the mode on, or change routes, DNS and the proxy. That only happens in a trial you start from the panel.
# To remove it: sudo /bin/bash @DIR@/remove.sh
set -eu
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
umask 022
DIR="@DIR@"
PLIST="@PLIST@"
stop() { echo "BATAL: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || stop "jalankan dengan sudo"
[ "$(uname -m)" = arm64 ] || stop "hanya untuk Mac Apple silicon"
OWNER=${SUDO_UID:-}
[[ $OWNER =~ ^[1-9][0-9]{2,9}$ ]] && [ "$OWNER" -ge 501 ] || stop "jalankan lewat sudo dari akun yang memakai MacPanel, bukan langsung sebagai root"
PARENT=$(dirname "$DIR")
[ ! -L "$PARENT" ] && [ "$(stat -f %u "$PARENT")" = 0 ] && [ $((0$(stat -f %Lp "$PARENT") & 022)) = 0 ] || stop "$PARENT bukan milik root atau bisa ditulis akun lain"
[ ! -L "$DIR" ] || stop "$DIR berupa symlink"

# Fingerprints of Homebrew's official mihomo @VERSION@ package: the package, then the program inside it. Updated together with MacPanel releases.
case "$(sw_vers -productVersion | cut -d. -f1)" in
@PINS@
  *) stop "versi macOS ini belum punya sidik jari mihomo yang diperiksa" ;;
esac

STAGE=$(mktemp -d "$PARENT/.macpanel-tun.XXXXXX")
trap 'rm -rf "$STAGE"' EXIT
sha() { shasum -a 256 "$1" | cut -d' ' -f1; }

# A normal account can write to programs in the Homebrew folder, so what is checked and used is the COPY, not the original.
LOCAL="@LOCAL@"
if [ -f "$LOCAL" ]; then head -c 200000000 "$LOCAL" >"$STAGE/macpanel-tun" || true; fi
if [ ! -s "$STAGE/macpanel-tun" ] || [ "$(sha "$STAGE/macpanel-tun")" != "$BIN" ]; then
  echo "mihomo di Mac ini bukan @VERSION@ resmi; mengunduh paket resmi Homebrew."
  curl -q -fsSL --proto '=https' --max-filesize 100000000 -m 300 -H 'Authorization: Bearer QQ==' -o "$STAGE/bottle.tgz" "https://ghcr.io/v2/homebrew/core/mihomo/blobs/sha256:$BOTTLE" || stop "unduhan gagal"
  [ "$(sha "$STAGE/bottle.tgz")" = "$BOTTLE" ] || stop "sidik jari paket tidak cocok"
  tar -xzOf "$STAGE/bottle.tgz" "mihomo/@VERSION@/bin/mihomo" >"$STAGE/macpanel-tun" || stop "paket tidak terbaca"
  rm -f "$STAGE/bottle.tgz"
fi
[ "$(sha "$STAGE/macpanel-tun")" = "$BIN" ] || stop "sidik jari mihomo tidak cocok; tidak ada yang dipasang"
echo "$BIN" >"$STAGE/core.sha256"
echo "@REV@" >"$STAGE/version"

cat >"$STAGE/tun.sh" <<'AKHIR_TUN_SH'
@TUN_SH@
AKHIR_TUN_SH
cat >"$STAGE/stop.sh" <<'AKHIR_STOP_SH'
@STOP_SH@
AKHIR_STOP_SH
cat >"$STAGE/remove.sh" <<'AKHIR_REMOVE_SH'
@REMOVE_SH@
AKHIR_REMOVE_SH
cat >"$STAGE/daemon.plist" <<'AKHIR_PLIST'
@PLIST_XML@
AKHIR_PLIST

mkdir "$STAGE/run" "$STAGE/box"
: >"$STAGE/events.log"
: >"$STAGE/box/request"
echo '{"v":1,"state":"off","reason":"","port":0,"strict":false,"answers":true,"left":0,"since":0,"beat":0,"nonce":"","changed":""}' >"$STAGE/box/status.json"
chown -R root:wheel "$STAGE"
chmod 755 "$STAGE" "$STAGE/box" "$STAGE/macpanel-tun" "$STAGE/tun.sh" "$STAGE/stop.sh" "$STAGE/remove.sh"
chmod 700 "$STAGE/run"
chmod 644 "$STAGE/core.sha256" "$STAGE/version" "$STAGE/events.log" "$STAGE/box/status.json" "$STAGE/daemon.plist"
# The only file your account may write to. Its folder belongs to root, so the file cannot be replaced, only filled in.
chown "$OWNER" "$STAGE/box/request"
chmod 600 "$STAGE/box/request"

WAS=0
if [ -e "$DIR" ]; then
  case "$(cat "$DIR/box/status.json" 2>/dev/null)" in *'"state":"on"'* | *'"state":"held"'* | *'"state":"waiting"'*) WAS=1 ;; esac
  /bin/bash "$DIR/stop.sh" || stop "pemasangan lama tidak bisa dihentikan"
  chflags -R nouchg "$DIR"
  rm -rf "$DIR"
fi
mv "$STAGE" "$DIR"
trap - EXIT
/bin/bash "$DIR/tun.sh" check || { rm -rf "$DIR"; rm -f "$PLIST"; stop "pemeriksaan gagal; semuanya dihapus lagi, tidak ada yang berubah"; }
mv -f "$DIR/daemon.plist" "$PLIST"
launchctl bootstrap system "$PLIST" || stop "launchd menolak; hapus dengan: sudo /bin/bash $DIR/remove.sh"
if [ $WAS = 1 ]; then
  echo "OK: terpasang. PERHATIAN: Semua aplikasi tadinya MENYALA dan sekarang MATI, jadi aplikasi keluar tanpa proxy."
  echo "Nyalakan lagi dari panel, tab Proxy, atau: @CLI@ tun trial && @CLI@ tun keep"
else
  echo "OK: terpasang dan masih MATI. Kembali ke panel, tab Proxy, untuk memulai percobaan."
fi
echo "Hentikan darurat kapan saja: sudo /bin/bash $DIR/stop.sh"
