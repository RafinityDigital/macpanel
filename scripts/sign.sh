#!/bin/bash
# Tandatangani biner panel dengan sertifikat lokal "MacPanel Local Signing" (keychain login Mac ini).
# Tujuan: izin macOS (Removable Volumes, Downloads, dst.) tetap berlaku setelah deploy. Biner tanpa tanda tangan
# dikenali TCC lewat cdhash, jadi setiap build baru dianggap aplikasi baru dan izinnya hilang.
# Tidak pernah menggagalkan build: tanpa sertifikat, atau bila keychain menolak/menunggu, biner tetap dipakai apa adanya.
# Yang ditandatangani salinan; biner asli baru diganti bila tanda tangan terbukti benar.
set -u
BIN=${1:?pakai: sign.sh <biner> [identifier]}
ID=${2:-com.macminiops.panel}
NAME="MacPanel Local Signing"
say() { if [ "${MACPANEL_LANG:-}" = en ]; then echo "  sign: $2"; else echo "sign: $1"; fi; }   # install.sh is in English
if ! security find-identity -p codesigning 2>/dev/null | grep -q "\"$NAME\""; then
  say "sertifikat '$NAME' tidak ada; $BIN tidak ditandatangani (izin macOS perlu diberikan ulang tiap deploy)" \
    "no '$NAME' certificate, so $BIN is not signed (macOS asks for its disk permissions again after each update)"
  exit 0
fi
TMP="$BIN.signing"
cp -p "$BIN" "$TMP" || exit 0
# codesign bisa menunggu dialog izin keychain tanpa batas; batasi SIGN_WAIT detik (default 30).
/usr/bin/codesign -f -s "$NAME" --identifier "$ID" "$TMP" 2>/dev/null &
pid=$!
for _ in $(seq 1 "${SIGN_WAIT:-30}"); do
  kill -0 "$pid" 2>/dev/null || break
  sleep 1
done
if kill -0 "$pid" 2>/dev/null; then
  kill "$pid" 2>/dev/null
  sleep 1
  rm -f "$TMP" "$TMP".cstemp
  say "codesign menunggu izin keychain (klik 'Always Allow' di layar Mac); $BIN tidak ditandatangani kali ini" \
    "codesign is waiting for the Keychain (click 'Always Allow' on the Mac's screen); $BIN is not signed this time"
  exit 0
fi
if wait "$pid" && /usr/bin/codesign -d -r- "$TMP" 2>&1 | grep -q 'certificate root'; then
  mv -f "$TMP" "$BIN"
  say "$BIN ditandatangani ($NAME, $ID)" "$BIN is signed ($NAME, $ID)"
else
  rm -f "$TMP" "$TMP".cstemp
  say "codesign gagal; $BIN tidak ditandatangani" "codesign failed; $BIN is not signed"
fi
exit 0
