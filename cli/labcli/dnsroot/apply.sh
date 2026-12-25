#!/bin/bash
# MacPanel, locked dnsmasq: write its configuration from the arguments, restart it, and put the old one back if it does not answer.
#   sudo /bin/bash @DIR@/apply.sh set tld=lab answer=127.0.0.1 [tld=...] [listen=100.64.0.1] [server=127.0.0.1#5053] [server=1.1.1.1#53]
#   /bin/bash @DIR@/apply.sh answers           only checks the answers for local names, no root needed
#   /bin/bash @DIR@/apply.sh internet <tries>  only checks one internet name, no root needed
#
# Every argument must match its whole pattern; a single unknown one cancels everything. No file owned by a normal account is read, so the
# dnsmasq options that run programs or write files have no way in.
set -u
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
umask 022
exec </dev/null

PORT=@PORT@
WAIT=@WAIT@ # seconds to wait for an answer; launchd may delay a process that was only just started
LABEL="@LABEL@"
PLIST="@PLIST@"
LOCK="@LOCK@"
DIR=$(cd "$(dirname "$0")" && pwd -P) || exit 1
CONF="$DIR/dnsmasq.conf"
MISS=""
stop() { echo "BATAL[$1] ${2:-}" >&2; exit 1; } # $1 = code; the sentence for it is in dnslock.py

# ---------------------------------------------------------------- arguments

suffix() { # same as domain.TLD_RE
  local l='[a-z]([a-z0-9-]{0,18}[a-z0-9])?'
  [ ${#1} -le 40 ] && [[ $1 =~ ^$l(\.$l){0,2}$ ]]
}
ip4() {
  local o='(0|[1-9][0-9]{0,2})' p
  [[ $1 =~ ^$o\.$o\.$o\.$o$ ]] || return 1
  for p in 1 2 3 4; do [ "${BASH_REMATCH[$p]}" -le 255 ] || return 1; done
}
tailnet() { ip4 "$1" && [ "${BASH_REMATCH[1]}" = 100 ] && [ "${BASH_REMATCH[2]}" -ge 64 ] && [ "${BASH_REMATCH[2]}" -le 127 ]; }
upstream() { # IP#port, and never this dnsmasq itself: that would be an endless loop
  local ip=${1%%#*} port=${1#*#}
  [[ $1 == *#* ]] && [[ $port =~ ^[1-9][0-9]{0,4}$ ]] && [ "$port" -le 65535 ] && ip4 "$ip" || return 1
  [ "${BASH_REMATCH[1]}" -ge 1 ] && [ "${BASH_REMATCH[1]}" -le 223 ] || return 1
  [ "$port" != "$PORT" ] || case $ip in 127.* | "$ANSWER" | "$LISTEN") return 1 ;; esac
}

parse() {
  local a v
  TLDS=() SERVERS=() ANSWER="" LISTEN=""
  for a in "$@"; do
    v=${a#*=}
    case $a in
      tld=*) suffix "$v" || stop args "$a"; TLDS+=("$v") ;;
      answer=*) [ -z "$ANSWER" ] && { [ "$v" = 127.0.0.1 ] || tailnet "$v"; } || stop args "$a"; ANSWER=$v ;;
      listen=*) [ -z "$LISTEN" ] && tailnet "$v" || stop args "$a"; LISTEN=$v ;;
      server=*) SERVERS+=("$v") ;;
      *) stop args "$a" ;;
    esac
  done
  [ ${#TLDS[@]} -ge 1 ] && [ ${#TLDS[@]} -le 2 ] || stop args tld
  [ -n "$ANSWER" ] || stop args answer
  [ ${#SERVERS[@]} -le 2 ] || stop args server
  for v in ${SERVERS[@]+"${SERVERS[@]}"}; do upstream "$v" || stop args "server=$v"; done
  # dnsmasq refuses to start at all, 127.0.0.1 included, when told to listen on an address this Mac does not have.
  [ -z "$LISTEN" ] || ifconfig | grep -qE "^[[:space:]]+inet ${LISTEN//./\\.} " || stop address "$LISTEN"
}

write() { # only inside this script's folder, and only what dnsmasq itself accepts
  local t s
  {
    echo "# Written by MacPanel as root (apply.sh). Change it in the panel or with the lab command: edits made here are lost at the next change."
    echo "port=$PORT"
    echo "listen-address=127.0.0.1${LISTEN:+,$LISTEN}"
    printf '%s\n' bind-interfaces no-resolv no-hosts domain-needed
    for t in "${TLDS[@]}"; do echo "address=/$t/$ANSWER"; done
    if [ ${#SERVERS[@]} -gt 0 ]; then
      echo strict-order
      for s in "${SERVERS[@]}"; do echo "server=$s"; done
    fi
  } >"$CONF.new" && chmod 644 "$CONF.new" || stop write "$CONF"
  "$DIR/dnsmasq" --test -C "$CONF.new" >/dev/null 2>&1 || { rm -f "$CONF.new"; stop refused; }
}

# ---------------------------------------------------------------- answers

once() { # MISS = what was not answered, for example "*.lab (127.0.0.1)"
  local a t ip
  MISS=""
  for a in $(sed -n 's/^listen-address=//p' "$CONF" | tr ',' ' '); do
    while IFS=/ read -r _ t ip; do
      [ "$(dig +short +time=1 +tries=1 -p "$PORT" "@$a" "macpanel-uji.$t" A 2>/dev/null)" = "$ip" ] || MISS="${MISS:+$MISS, }*.$t ($a)"
    done < <(grep '^address=/' "$CONF")
  done
  [ -z "$MISS" ]
}
holds() { # the process of this launchd job owns the port; another dnsmasq that kept it would give the same answers
  local pid
  pid=$(launchctl print "system/$1" 2>/dev/null | sed -n 's/^[[:space:]]*pid = \([0-9][0-9]*\)$/\1/p' | head -1)
  [ -n "$pid" ] && lsof -nP -a -p "$pid" -iUDP@127.0.0.1:"$PORT" >/dev/null 2>&1 || { MISS="127.0.0.1:$PORT"; return 1; }
}
answers() { # $1 = the launchd job that must be the one answering (needs root); without it anyone may answer
  local end=$((SECONDS + WAIT))
  until once && { [ -z "${1:-}" ] || holds "$1"; }; do
    [ $SECONDS -lt $end ] || return 1
    sleep 0.3
  done
}
internet() {
  local n
  for ((n = 0; n < $1; n++)); do
    dig +short +time=2 +tries=1 -p "$PORT" @127.0.0.1 example.com A 2>/dev/null | grep -qE '^[0-9.]+$' && return 0
    sleep 1
  done
  return 1
}

alone() { # one change at a time: one that was cancelled may still be putting things back. /var/run is emptied at every boot
  ln -sn $$ "$LOCK" 2>/dev/null && return 0
  [ "$(ps -o comm= -p "$(readlink "$LOCK")" 2>/dev/null)" != /bin/bash ] && rm -f "$LOCK" && ln -sn $$ "$LOCK" 2>/dev/null
}
restart() {
  if launchctl print "system/$LABEL" >/dev/null 2>&1; then
    launchctl kickstart -k "system/$LABEL" >/dev/null 2>&1
  else
    launchctl enable "system/$LABEL" >/dev/null 2>&1
    launchctl bootstrap system "$PLIST" >/dev/null 2>&1
  fi
}

case "${1:-}" in
  answers) answers "${2:-}" || { echo "$MISS"; exit 1; } ;;
  internet) internet "${2:-1}" ;;
  write) # used by install.sh on the folder it is putting together
    shift
    parse "$@"
    write
    mv -f "$CONF.new" "$CONF"
    ;;
  set)
    shift
    [ "$(id -u)" = 0 ] || stop root
    [ "$(stat -f %u "$DIR")" = 0 ] && [ $((0$(stat -f %Lp "$DIR") & 022)) = 0 ] || stop folder "$DIR"
    parse "$@"
    alone || stop busy
    trap 'rm -f "$LOCK"' EXIT
    write
    trap '' INT TERM HUP # the next few seconds must not stop halfway
    cp -p "$CONF" "$CONF.prev" || stop write "$CONF"
    mv -f "$CONF.new" "$CONF"
    if restart && answers "$LABEL"; then
      rm -f "$CONF.prev"
      exit 0
    fi
    lost=${MISS:-127.0.0.1:$PORT}
    mv -f "$CONF.prev" "$CONF"
    restart
    answers "$LABEL" || stop stuck "$MISS"
    stop silent "$lost"
    ;;
  *) sed -n 2,5p "$0"; exit 2 ;;
esac
