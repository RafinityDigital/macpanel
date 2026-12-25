#!/bin/bash
# MacPanel, locked dnsmasq: remove it.
#   sudo /bin/bash @DIR@/remove.sh          stop and delete it; local names are no longer answered (used by lab uninstall)
#   sudo /bin/bash @DIR@/remove.sh old      back to the Homebrew service; the locked one is only deleted once the old one is proven to answer
# Only @DIR@ and @PLIST@ are deleted.
set -u
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
umask 022
exec </dev/null
DIR="@DIR@"
PLIST="@PLIST@"
LABEL="@LABEL@"
OLD="@OLD@"
OLDP="@OLDP@"
FW="@FW@"
LOCK="@LOCK@"
stop() { echo "BATAL[$1] ${2:-}" >&2; exit 1; } # the sentence for each code is in dnslock.py
[ "$(id -u)" = 0 ] || stop root

alone() { # one change at a time: one that was cancelled may still be putting things back. /var/run is emptied at every boot
  ln -sn $$ "$LOCK" 2>/dev/null && return 0
  [ "$(ps -o comm= -p "$(readlink "$LOCK")" 2>/dev/null)" != /bin/bash ] && rm -f "$LOCK" && ln -sn $$ "$LOCK" 2>/dev/null
}
loaded() { launchctl print "system/$1" >/dev/null 2>&1; }
unload() {
  launchctl bootout "system/$1" >/dev/null 2>&1
  for _ in {1..60}; do loaded "$1" || return 0; sleep 0.25; done
  return 1
}
load() { # unload first: after a power cut during the switch both jobs are loaded
  unload "$1"
  launchctl enable "system/$1" >/dev/null 2>&1
  for _ in 1 2 3 4; do # right after a bootout this is sometimes refused with "5: Input/output error"
    launchctl bootstrap system "$2" >/dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

alone || stop busy
trap 'rm -f "$LOCK"' EXIT
trap '' INT TERM HUP # the next few seconds must not stop halfway
if [ "${1:-}" = old ]; then
  [ -f "$DIR/old.plist" ] || stop gone "$DIR/old.plist"
  net=0
  if grep -q '^server=' "$DIR/dnsmasq.conf" && /bin/bash "$DIR/apply.sh" internet 1; then net=1; fi
  # Both plists exist during the switch: if the power fails halfway, one of them still answers after the next boot.
  cp "$DIR/old.plist" "$OLDP.new" && chown root:wheel "$OLDP.new" && chmod 644 "$OLDP.new" && mv -f "$OLDP.new" "$OLDP" || stop write "$OLDP"
  unload "$LABEL"
  miss=""
  if load "$OLD" "$OLDP"; then
    miss=$(/bin/bash "$DIR/apply.sh" answers "$OLD") && { [ $net = 0 ] || /bin/bash "$DIR/apply.sh" internet 8 || { miss=example.com; false; }; }
  else false; fi || {
    unload "$OLD"
    rm -f "$OLDP"
    load "$LABEL" "$PLIST"
    /bin/bash "$DIR/apply.sh" answers "$LABEL" >/dev/null || stop stuck
    stop old_silent "$miss"
  }
else
  unload "$LABEL"
fi
rm -f "$PLIST"
"$FW" --remove "$DIR/dnsmasq" >/dev/null 2>&1
rm -rf "$DIR"
[ ! -e "$DIR" ] && [ ! -e "$PLIST" ] || stop left "$DIR"
