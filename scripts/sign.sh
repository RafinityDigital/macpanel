#!/bin/bash
# Sign the panel binary with the local certificate "MacPanel Local Signing" (login keychain of this Mac).
# Goal: macOS permissions (Removable Volumes, Downloads, etc.) stay in force after a deploy. TCC recognizes an unsigned binary by its cdhash, so every new build
# counts as a new app and the permissions are lost.
# Never makes the build fail: without the certificate, or when the keychain refuses or waits, the binary is used as it is.
# A copy is signed; the original binary is replaced only when the signature is proven to be correct.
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
# codesign can wait for the keychain permission dialog without end; limit it to SIGN_WAIT seconds (default 30).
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
