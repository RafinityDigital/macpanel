#!/bin/bash
# MacPanel, locked dnsmasq: install and update. Run by `lab dns lock` with sudo; to read it first: lab dns script install
#
# What it does:
#   1. copies dnsmasq from Homebrew to @DIR@ (owned by root), and refuses it if it loads libraries from outside macOS;
#   2. writes its configuration from checked arguments (apply.sh); no configuration file in a folder of a normal account is read;
#   3. replaces the service @OLD@ with the LaunchDaemon @LABEL@;
#   4. tests the answers, and puts everything back as it was if something is not answered.
# To go back to the old way: lab dns unlock
set -u
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
umask 022
DIR="@DIR@"
PLIST="@PLIST@"
LABEL="@LABEL@"
OLD="@OLD@"
OLDP="@OLDP@"
SRC="@BINARY@"
RESOLVERS="@RESOLVERS@"
FW="@FW@"
LOCK="@LOCK@"
PARENT=$(dirname "$DIR")
PREV="$PARENT/.macpanel-dns.prev"
STAGE="" STEP=prepare MINE=0 WAS=0 HAD=0 BASE=0 NET=0 MADE="" CODE="" SAY=""

stop() { CODE=$1 SAY=${2:-}; exit 1; } # the sentence for each code is in dnslock.py
alone() { # one change at a time: one that was cancelled may still be putting things back. /var/run is emptied at every boot
  ln -sn $$ "$LOCK" 2>/dev/null && return 0
  [ "$(ps -o comm= -p "$(readlink "$LOCK")" 2>/dev/null)" != /bin/bash ] && rm -f "$LOCK" && ln -sn $$ "$LOCK" 2>/dev/null
}
root_only() { [ ! -L "$1" ] && [ "$(stat -f %u "$1")" = 0 ] && [ $((0$(stat -f %Lp "$1") & 022)) = 0 ]; }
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

back() { # as it was before this command; fails only when what used to answer no longer does
  local z check=$STAGE
  unload "$LABEL"
  rm -f "$PLIST"
  for z in $MADE; do rm -f "$RESOLVERS/$z"; done
  if [ $WAS = 1 ]; then
    if [ -d "$PREV" ]; then rm -rf "$DIR"; mv "$PREV" "$DIR"; fi
    check=$DIR
    cp -p "$DIR/daemon.plist" "$PLIST" && load "$LABEL" "$PLIST"
  else
    [ -d "$STAGE" ] || cp -Rp "$DIR" "$STAGE" # apply.sh and its configuration are still needed to test the old one
    "$FW" --remove "$DIR/dnsmasq" >/dev/null 2>&1
    rm -rf "$DIR"
    if [ $HAD = 1 ]; then
      [ -f "$OLDP" ] || { cp "$STAGE/old.plist" "$OLDP" && chmod 644 "$OLDP"; }
      loaded "$OLD" || load "$OLD" "$OLDP"
    fi
  fi
  [ $BASE = 0 ] || /bin/bash "$check/apply.sh" answers >/dev/null
}
finish() {
  local rc=$?
  trap - EXIT
  trap '' INT TERM HUP
  if [ $STEP = switch ]; then
    [ -n "$CODE" ] || CODE=stopped
    back || CODE=stuck
  fi
  [ -z "$STAGE" ] || rm -rf "$STAGE"
  [ $MINE = 0 ] || rm -f "$LOCK"
  [ -z "$CODE" ] || echo "BATAL[$CODE] $SAY" >&2
  exit "$rc"
}
trap finish EXIT
trap 'exit 1' INT TERM HUP

[ "$(id -u)" = 0 ] || stop root
alone || stop busy
MINE=1
p=$DIR
while [ "$p" != / ]; do
  p=$(dirname "$p")
  root_only "$p" || stop folder "$p"
done
root_only "$(dirname "$PLIST")" || stop folder "$(dirname "$PLIST")"
rm -rf "$PARENT"/.macpanel-dns.?????? # left over from an attempt cut short by a power failure
if [ ! -e "$DIR" ] && [ -d "$PREV" ]; then mv "$PREV" "$DIR"; fi # an update cut short between its two moves
if [ -e "$DIR" ] || [ -L "$DIR" ]; then
  root_only "$DIR" || stop folder "$DIR"
  WAS=1
fi

# ---------------------------------------------------------------- prepare everything while the old one still answers

# A normal account can write to the Homebrew folder, so what is checked and used is the COPY. Its folder stays 0700 until the content is proven
# to be a program: the path in Homebrew could point to a file only root may read.
[ -f "$SRC" ] || stop missing
STAGE=$(mktemp -d "$PARENT/.macpanel-dns.XXXXXX") || stop write "$PARENT"
head -c 20000000 "$SRC" >"$STAGE/dnsmasq" || stop missing
word() { od -An -t"$1"4 -j"$2" -N4 "$STAGE/dnsmasq" | tr -d ' '; }
[ "$(word x 0)" = feedfacf ] || stop binary
# The Mach-O header holds every path macOS looks up when the program starts. Not read with otool: that follows the selected Xcode, whose folder
# may belong to a normal account.
paths=$(tail -c +33 "$STAGE/dnsmasq" | head -c "$(word u 20)" | tr -c '[:print:]' '\n' | grep -E '.{6}' | grep /) # shorter = number bytes that happen to be "/"
[ -n "$paths" ] || stop binary
bad=$(printf '%s\n' "$paths" | grep -vE '^/(usr/lib|System/Library)/' | head -1)
[ -z "$bad" ] || stop library "$bad"
chmod 755 "$STAGE/dnsmasq"
said=$("$STAGE/dnsmasq" --version 2>/dev/null </dev/null | sed -n '1s/^Dnsmasq version \([0-9][0-9A-Za-z.]*\) .*/\1/p')
[ -n "$said" ] || stop binary
REAL=$(cd "$(dirname "$SRC")" 2>/dev/null && pwd -P)/dnsmasq
version=$(basename "${REAL%/*/*}") # the folder name in the Cellar, which includes the Homebrew revision (2.93_1)
[[ $version =~ ^[0-9][0-9A-Za-z._]{0,19}$ ]] || version=$said
echo "$version" >"$STAGE/dnsmasq.version"
echo "@REV@" >"$STAGE/version"

cat >"$STAGE/apply.sh" <<'END_APPLY_SH'
@APPLY_SH@
END_APPLY_SH
cat >"$STAGE/remove.sh" <<'END_REMOVE_SH'
@REMOVE_SH@
END_REMOVE_SH
cat >"$STAGE/daemon.plist" <<'END_PLIST'
@PLIST_XML@
END_PLIST
cat >"$STAGE/old.plist" <<'END_PLIST'
@OLD_XML@
END_PLIST
said=$(/bin/bash "$STAGE/apply.sh" write "$@" 2>&1) || {
  [[ $said =~ BATAL\[([a-z_]+)\]\ ?(.*) ]] && stop "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
  stop refused
}
chown -R root:wheel "$STAGE"
chmod 755 "$STAGE" "$STAGE/apply.sh" "$STAGE/remove.sh"
chmod 644 "$STAGE"/*.plist "$STAGE/dnsmasq.conf" "$STAGE/dnsmasq.version" "$STAGE/version"

# What is not answered before the switch cannot be used to judge the result. A dnsmasq that is already silent (for example because the Tailscale
# address it listened on is gone) is exactly what this command repairs, so that is no reason to stop.
if loaded "$OLD"; then HAD=1; fi
if [ $((WAS + HAD)) -gt 0 ]; then
  if [ $WAS = 1 ]; then now=$DIR; else now=$STAGE; fi
  if /bin/bash "$now/apply.sh" answers >/dev/null; then BASE=1; fi
  if [ $BASE = 1 ] && grep -q '^server=' "$now/dnsmasq.conf"; then
    /bin/bash "$now/apply.sh" internet 3 || stop offline
    NET=1
  fi
fi

# ---------------------------------------------------------------- switch: local DNS is silent for a few seconds here

STEP=switch
if [ $WAS = 1 ]; then
  unload "$LABEL"
  rm -rf "$PREV"
  mv "$DIR" "$PREV" || stop write "$DIR"
fi
mv "$STAGE" "$DIR" || stop write "$DIR"
# The macOS application firewall knows a program by its path. Without this, questions from other devices can be held back while tests from this Mac
# still pass. Only when there is an address for other devices, and not when you blocked the old dnsmasq.
if grep -q '^listen-address=.*,' "$DIR/dnsmasq.conf" && ! "$FW" --getappblocked "$REAL" 2>/dev/null | grep -qw blocked; then
  "$FW" --remove "$DIR/dnsmasq" >/dev/null 2>&1
  "$FW" --add "$DIR/dnsmasq" >/dev/null 2>&1
  "$FW" --unblockapp "$DIR/dnsmasq" >/dev/null 2>&1
fi
# The new plist is in place before the old service is stopped: if the power fails halfway, one of them still answers after the next boot.
cp -p "$DIR/daemon.plist" "$PLIST" || stop write "$PLIST"
[ $HAD = 0 ] || unload "$OLD"
load "$LABEL" "$PLIST" || stop launchd
if [ $((WAS + HAD)) = 0 ]; then # first start: this Mac does not know yet where to ask for local names
  for z in $(sed -n 's|^address=/\([^/]*\)/.*|\1|p' "$DIR/dnsmasq.conf"); do
    if [ -e "$RESOLVERS/$z" ] || [ -L "$RESOLVERS/$z" ]; then continue; fi
    mkdir -p "$RESOLVERS" && echo "nameserver 127.0.0.1" >"$RESOLVERS/$z" && MADE="$MADE $z"
  done
fi
miss=$(/bin/bash "$DIR/apply.sh" answers "$LABEL") || stop silent "$miss"
[ $NET = 0 ] || /bin/bash "$DIR/apply.sh" internet 8 || stop silent example.com

# ---------------------------------------------------------------- proven to answer

STEP=finished STAGE=""
rm -f "$OLDP"
rm -rf "$PREV"
echo "dnsmasq $version"
