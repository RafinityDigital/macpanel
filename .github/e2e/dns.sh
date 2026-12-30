#!/bin/bash
# Locks dnsmasq for real on a disposable Mac: root, launchd, port 53. One step per call, in the order of .github/workflows/dns.yml.
# It takes over port 53 and overwrites Homebrew files, so it refuses to run anywhere but on a GitHub runner.
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "only for a GitHub runner" >&2; exit 1; }
cd "$(dirname "$0")/../.."
BREW=/opt/homebrew
DIR=/Library/MacPanelDNS
NEW=/Library/LaunchDaemons/com.macminiops.dnsmasq.plist
TMP=${RUNNER_TEMP:?}
FIRST=100.64.0.5   # stand-ins for the Tailscale address before and after it changes
SECOND=100.64.0.6

macpanel() { python3 cli/macpanel "$@"; }
fail() { echo "FAILED: $*" >&2; exit 1; }
answers() { # server, name, expected address; dnsmasq may need a moment after a restart
  local got=""
  for _ in {1..20}; do
    got=$(dig +short +time=1 +tries=1 "@$1" "$2" A || true)
    [ "$got" != "$3" ] || return 0
    sleep 1
  done
  fail "$2 at $1: expected '$3', got '$got'"
}
holder() { sudo lsof -nP -a -c dnsmasq -t -iUDP@127.0.0.1:53 || true; }
old_plist() { ls /Library/LaunchDaemons/{sh.brew,homebrew.mxcl}.dnsmasq.plist 2> /dev/null || true; } # current and older Homebrew
runs_from() { # the program that holds port 53 was started from this folder
  local pid cmd
  pid=$(holder | head -1)
  [ -n "$pid" ] || fail "no dnsmasq holds port 53"
  cmd=$(ps -o command= -p "$pid")
  [[ $cmd == "$1"/* ]] || fail "port 53 is held by: $cmd"
}
nothing_left() {
  local f
  for f in "$DIR" "$NEW" /Library/.macpanel-dns.*; do [ ! -e "$f" ] || fail "left behind: $f"; done
  [ ! -L /var/run/macpanel-dns.lock ] || fail "the lock is still there"
  if launchctl print system/com.macminiops.dnsmasq > /dev/null 2>&1; then fail "the job is still loaded"; fi
}
address() { # give this Mac an address and let a stand-in for tailscale report it
  sudo ifconfig lo0 alias "$1"
  printf '#!/bin/sh\necho %s\n' "$1" > "$BREW/bin/tailscale"
  chmod 755 "$BREW/bin/tailscale"
}
status() {
  local out
  out=$(macpanel dns status)
  echo "$out"
  jq -e "$1" <<< "$out" > /dev/null || fail "macpanel dns status: $1"
}
change() { # the same call macpanel domain and macpanel doh make
  (cd cli && python3 -c 'import json, sys
from labcli import dnslock, firewall
dnslock.change(firewall.Runner(), **json.loads(sys.argv[1]))' "$1")
}

old_way() { # what install.sh and `sudo brew services start dnsmasq` used to leave behind
  printf '%s\n' port=53 listen-address=127.0.0.1 bind-interfaces no-resolv no-hosts domain-needed address=/lab/127.0.0.1 > "$BREW/etc/dnsmasq.conf"
  sudo brew services start dnsmasq
  answers 127.0.0.1 x.lab 127.0.0.1
  runs_from "$BREW"
  status '.state == "open" and .problem == "" and .plan.answer == "127.0.0.1"'
}

failure() { # another program keeps port 53 of the second address, so the new dnsmasq cannot start: the old one must come back
  address "$FIRST"
  sudo python3 -c 'import os, socket, sys, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind((sys.argv[1], 53))
open(sys.argv[2], "w").write(str(os.getpid()))
time.sleep(600)' "$FIRST" "$TMP/holder" &
  for _ in {1..20}; do [ ! -s "$TMP/holder" ] || break; sleep 0.5; done
  if macpanel dns lock --tailnet 2> "$TMP/why"; then fail "locking worked although the port was taken"; fi
  cat "$TMP/why"
  grep -q 'semuanya dikembalikan seperti semula' "$TMP/why"
  sudo kill "$(cat "$TMP/holder")"
  nothing_left
  [ -n "$(old_plist)" ] || fail "the old plist is gone"
  answers 127.0.0.1 x.lab 127.0.0.1
  runs_from "$BREW"
}

lock() {
  macpanel dns lock --tailnet
  answers 127.0.0.1 x.lab "$FIRST"
  answers "$FIRST" x.lab "$FIRST"
  runs_from "$DIR"
  [ -z "$(old_plist)" ] || fail "the Homebrew service is still installed"
  status '.state == "locked" and .update == []'
  ls -la "$DIR" "$NEW"
  [ "$(stat -f '%Su:%Sg' "$DIR" "$DIR"/* "$NEW" | sort -u)" = root:wheel ] || fail "not everything belongs to root:wheel"
  local f
  for f in "$DIR" "$DIR"/* "$NEW"; do [ ! -w "$f" ] || fail "a normal account can write to $f"; done
  if grep "$BREW" "$NEW" "$DIR/dnsmasq.conf"; then fail "the locked service still points to Homebrew"; fi
}

homebrew_changes() { # the point of it all: whatever a normal account does to the Homebrew files, root keeps running the locked ones
  # `sudo brew services start` gives the program itself to root, but not the folder with the link that launchd used to follow
  local link=$BREW/opt/dnsmasq
  cp "$BREW/etc/dnsmasq.conf" "$TMP/dnsmasq.conf"
  mv "$link" "$TMP/link"
  mkdir -p "$link/sbin"
  printf '#!/bin/sh\nid -u > %s/ran\n' "$TMP" > "$link/sbin/dnsmasq"
  chmod 755 "$link/sbin/dnsmasq"
  printf 'port=53\nlisten-address=127.0.0.1\naddress=/lab/203.0.113.66\n' > "$BREW/etc/dnsmasq.conf"
  sudo launchctl kickstart -k system/com.macminiops.dnsmasq
  answers 127.0.0.1 x.lab "$FIRST"
  sudo launchctl bootout system/com.macminiops.dnsmasq # what a reboot does: launchd reads the plist again
  for _ in {1..40}; do launchctl print system/com.macminiops.dnsmasq > /dev/null 2>&1 || break; sleep 0.5; done
  for _ in {1..5}; do if sudo launchctl bootstrap system "$NEW"; then break; fi; sleep 1; done # sometimes refused right after a bootout
  answers 127.0.0.1 x.lab "$FIRST"
  runs_from "$DIR"
  [ ! -e "$TMP/ran" ] || fail "the replaced program ran as user $(cat "$TMP/ran")"
  rm -rf "$link"
  mv "$TMP/link" "$link"
  cp "$TMP/dnsmasq.conf" "$BREW/etc/dnsmasq.conf"
}

changes() { # a second suffix, then forwarding on and off, then a value that must be refused
  change '{"tlds": ["test", "lab"]}'
  answers 127.0.0.1 x.test "$FIRST"
  answers 127.0.0.1 x.lab "$FIRST"
  "$BREW/opt/dnsmasq/sbin/dnsmasq" --keep-in-foreground --pid-file= -C /dev/null --port=5300 --listen-address=127.0.0.1 --bind-interfaces --no-resolv --no-hosts --address=/example.com/192.0.2.9 &
  local upstream=$!
  change '{"servers": ["127.0.0.1#5300"]}'
  answers 127.0.0.1 example.com 192.0.2.9
  change '{"servers": [], "tlds": ["lab"]}'
  answers 127.0.0.1 example.com ""
  kill "$upstream"
  if sudo /bin/bash "$DIR/apply.sh" set tld=lab answer=127.0.0.1 dhcp-script=/tmp/x; then fail "an unknown option was accepted"; fi
  answers 127.0.0.1 x.lab "$FIRST"
}

moved() { # the Tailscale address changes: dnsmasq cannot start any more, the panel says so, and locking again repairs it
  sudo ifconfig lo0 -alias "$FIRST"
  address "$SECOND"
  status '.update == ["address"] and .old_address == "'"$FIRST"'"'
  sudo launchctl kickstart -k system/com.macminiops.dnsmasq || true
  sleep 2
  status '.update == ["address", "silent"]'
  macpanel dns lock
  answers "$SECOND" x.lab "$SECOND"
  status '.update == []'
}

unlock() {
  macpanel dns unlock
  nothing_left
  runs_from "$BREW"
  answers "$SECOND" x.lab "$SECOND"
  status '.state == "open" and .problem == ""'
}

remove() { # what macpanel uninstall runs
  macpanel dns lock
  sudo /bin/bash "$DIR/remove.sh"
  nothing_left
  [ -z "$(old_plist)" ] || fail "the Homebrew service came back"
  [ -z "$(holder)" ] || fail "port 53 is still held"
}

case "${1:-}" in
  old_way | failure | lock | homebrew_changes | changes | moved | unlock | remove) "$1" ;;
  *) echo "unknown step: ${1:-}" >&2; exit 2 ;;
esac
