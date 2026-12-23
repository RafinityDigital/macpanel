#!/bin/bash
# MacPanel, mode "Semua aplikasi": hentikan lalu hapus semua yang dipasang install.sh.
#   sudo /bin/bash @DIR@/remove.sh
# Yang dihapus hanya @DIR@ dan @PLIST@.
set -u
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
[ "$(id -u)" = 0 ] || { echo "jalankan dengan sudo" >&2; exit 1; }
if [ -f "@DIR@/stop.sh" ]; then /bin/bash "@DIR@/stop.sh" || exit 1; else launchctl bootout system/@LABEL@ 2>/dev/null; fi
rm -f "@PLIST@"
chflags -R nouchg "@DIR@" 2>/dev/null
rm -rf "@DIR@"
[ ! -e "@DIR@" ] && [ ! -e "@PLIST@" ] || { echo "GAGAL: masih ada sisa di @DIR@ atau @PLIST@"; exit 1; }
echo "OK: mode Semua aplikasi dihapus."
