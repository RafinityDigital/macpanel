#!/bin/bash
# MacPanel, "All apps" mode: its only program that runs as root (besides the mihomo core it starts).
#
# All it does: create a TUN interface, send every app to ONE SOCKS port of the panel on 127.0.0.1, and put everything back. When WARP itself holds
# the routes (link 2) there is no TUN: what is left is the strict-mode fence and watching the routes. It holds no account, password or server address; those stay in the mihomo of your own account.
#
# The only input from a normal account is the file box/request: its folder belongs to root, so the file cannot be swapped for a symlink or a pipe,
# and its whole content must match the patterns in parse_request. Nothing else is read, let alone run, from a folder a normal account can write to.
#
# Started by launchd:  tun.sh run     Check without turning anything on:  sudo tun.sh check
set -u
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
umask 022

DIR="@DIR@"
RUN="$DIR/run"         # 0700, root only
BOX="$DIR/box"         # request (written by a normal account), status.json (written by root)
CORE="$DIR/macpanel-tun"
IF=utun233
CHECK_PORT=40399       # temporary port for the check; outside the range used for connections
FUSE=@FUSE@            # extra seconds before the second safety switch cuts it off by itself
TRIAL=@TRIAL@          # seconds; a trial that is not confirmed ends by itself
GRACE=@GRACE@          # seconds a connection may stay silent before it counts as dead (same as the system proxy guard)
PROBE_EVERY=@PROBE@    # seconds between two connection tests
SETTLE=@SETTLE@        # seconds to wait for routes and DNS to return to how they were
URLS="https://www.gstatic.com/generate_204 https://cp.cloudflare.com/generate_204"
NETS="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
WARP_PORT=40000
WARP_NETS="162.159.192.0/21 2606:4700:100::/46" # entry points of Cloudflare WARP, not websites

HANG=@HANG@            # seconds without a sign of life before this service counts as stuck

KEPT=false # what failed is a mode that was already kept, not a trial
AFTER_WARP=0 # a WARP that was just released needs a few seconds to withdraw its routes: how many half seconds we waited
LINK=0     # 0 = UDP is refused, 1 = UDP goes through the connection as well, 2 = WARP holds the routes itself (TCP and UDP)
PHASE="" STATE=off REASON="" PORT=0 STRICT=0 NONCE="" CHANGED="" SINCE=0
CORE_PID="" FUSE_PID="" PROBE_PID="" UP=0 GW4="" GW6="" TS_IF=""
WHY="" BAD=0 GOOD=0 ANSWERS=true CRASHES=0 RETRY=0 T=0 LEFT=0
EP=()

# System commands with a time limit; exit code 142 = out of time. Seen on 2026-12-24: `route -n get` waited for a kernel answer that never came,
# and the whole service stopped with it.
lim() { /usr/bin/perl -e 'alarm shift; exec @ARGV or exit 127' "$@"; }

log() { echo "$(date '+%F %T') $*" >>"$DIR/events.log"; }

# ---------------------------------------------------------------- status

status() { # status.json is replaced as a whole; its reader never sees half of it
  cat >"$RUN/status.new" <<EOF
{"v":1,"state":"$STATE","reason":"$REASON","port":$PORT,"strict":$([ "$STRICT" = 1 ] && echo true || echo false),"answers":$ANSWERS,"left":$LEFT,"since":$SINCE,"beat":$(date +%s),"nonce":"$NONCE","changed":"$CHANGED","kept":$KEPT,"link":$LINK}
EOF
  chmod 644 "$RUN/status.new" && mv -f "$RUN/status.new" "$BOX/status.json"
}

to() { # to STATE [REASON]
  if [ "$STATE/$REASON" != "$1/${2:-}" ]; then
    SINCE=$(date +%s)
    log "$1 ${2:-}"
  fi
  STATE=$1 REASON=${2:-}
  status
}

# ---------------------------------------------------------------- requests

valid_ip() { # public addresses only: a direct route to a private or tailnet address would send Tailscale traffic to the home router
  local o='(0|[1-9][0-9]{0,2})' p a b
  if [[ $1 =~ ^$o\.$o\.$o\.$o$ ]]; then
    for p in 1 2 3 4; do [ "${BASH_REMATCH[$p]}" -le 255 ] || return 1; done
    a=${BASH_REMATCH[1]} b=${BASH_REMATCH[2]}
    [ "$a" -ge 1 ] && [ "$a" -le 223 ] || return 1
    case $a.$b in
      10.* | 127.* | 169.254 | 192.168 | 198.1[89]) return 1 ;;
      100.*) [ "$b" -lt 64 ] || [ "$b" -gt 127 ] ;;
      172.*) [ "$b" -lt 16 ] || [ "$b" -gt 31 ] ;;
    esac
  else # IPv6 only in full form, and only public addresses (2000::/3)
    [[ $1 =~ ^[23][0-9a-f]{3}(:[0-9a-f]{4}){7}$ ]]
  fi
}

# File format:  v2 <nonce> <seconds> <action> <port> <strict> <link>  then at most 32 lines "ep <ip>", then "end".
parse_request() {
  local f=$1 line n=0 done=0
  R_EP=()
  [ "$(wc -c <"$f")" -le 4096 ] || return 1
  [ "$(tr -d '0-9a-z .:\n' <"$f" | wc -c)" -eq 0 ] || return 1
  while IFS= read -r line; do
    n=$((n + 1))
    [ $done = 0 ] || return 1
    if [ $n = 1 ]; then
      [[ $line =~ ^v2\ ([0-9a-f]{16})\ ([1-9][0-9]{9})\ (trial|confirm|set|off)\ ([0-9]{1,5})\ ([01])\ ([012])$ ]] || return 1
      R_NONCE=${BASH_REMATCH[1]} R_TIME=${BASH_REMATCH[2]} R_ACT=${BASH_REMATCH[3]} R_PORT=$((10#${BASH_REMATCH[4]})) R_STRICT=${BASH_REMATCH[5]} R_LINK=${BASH_REMATCH[6]}
    elif [ "$line" = end ]; then
      done=1
    else
      [ $n -le 33 ] && [ "${line%% *}" = ep ] && valid_ip "${line#ep }" || return 1
      R_EP+=("${line#ep }")
    fi
  done <"$f"
  [ $done = 1 ] || return 1
  case $R_ACT in trial | set) [ "$R_PORT" -ge 40000 ] && [ "$R_PORT" -le 40398 ] || return 1 ;; esac
  [ "$R_LINK" != 2 ] || [ "$R_PORT" = $WARP_PORT ]
}

take_request() { # 0 = there is a new, valid and fresh request
  local age
  head -c 4097 "$BOX/request" >"$RUN/req" 2>/dev/null || return 1
  [ -s "$RUN/req" ] || return 1
  cmp -s "$RUN/req" "$RUN/req.last" && return 1
  cp "$RUN/req" "$RUN/req.last"
  parse_request "$RUN/req" || return 1
  age=$(($(date +%s) - R_TIME))
  [ $age -ge -5 ] && [ $age -le 60 ] || return 1 # an old request must not come back to life, for example after the Mac restarts
}

adopt() { PORT=$R_PORT STRICT=$R_STRICT LINK=$R_LINK EP=(${R_EP[@]+"${R_EP[@]}"}); }

save_kept() { # only after the trial is confirmed; this file is what turns the mode on again at boot
  { echo "v2 0000000000000000 1000000000 set $PORT $STRICT $LINK"; for ip in ${EP[@]+"${EP[@]}"}; do echo "ep $ip"; done; echo end; } >"$RUN/kept.new"
  mv -f "$RUN/kept.new" "$RUN/kept"
}

# ---------------------------------------------------------------- checks

root_only() { [ ! -L "$1" ] && [ "$(stat -f %u "$1")" = 0 ] && [ $((0$(stat -f %Lp "$1") & 022)) = 0 ]; }

trusted() { # everything root runs belongs to root, cannot be written by anyone else, and the core is still the one that was installed
  local p want
  for p in "$DIR" "$RUN" "$BOX" "$CORE" "$DIR/tun.sh" "$DIR/core.sha256"; do root_only "$p" || return 1; done
  want=$(cat "$DIR/core.sha256")
  [ "$(shasum -a 256 "$CORE" | cut -d' ' -f1)" = "$want" ]
}

as_nobody() { sudo -n -u nobody "$@"; }
http() { as_nobody curl -q -s -o /dev/null -w '%{http_code}' "$@" 2>/dev/null; }
reach() {
  local u by=(--socks5-hostname "127.0.0.1:$PORT") # $1 = seconds allowed per address
  if [ "$LINK" = 2 ]; then
    on_tun || return 1 # without WARP's routes any answer comes from the normal path
    by=(--noproxy '*')
  fi
  for u in $URLS; do [ "$(http -m "${1:-6}" "${by[@]}" "$u")" = 204 ] && return 0; done
  return 1
}
through() { # right after the routes move macOS refuses connections for a moment, so one test that fails at once does not mean anything yet
  local u code rc end=$((SECONDS + 2 * SETTLE))
  while :; do
    for u in $URLS; do
      code=$(http -m 5 --noproxy '*' "$u")
      rc=$?
      [ "$code" = 204 ] && { [ "$LINK" != 2 ] || on_tun; } && return 0
    done
    alive && [ $SECONDS -lt $end ] || break
    sleep 1
  done
  log "uji internet gagal: curl $rc, HTTP ${code:-000}"
  return 1
}

# Flag I = a route tied to an interface (also those added by pass_up); what is looked for here is the main default route.
def4() { lim 5 netstat -rn -f inet | awk '$1 == "default" && $3 !~ /I/ && $4 ~ /^(en|bridge)[0-9]+$/ { print $2 " " $4; exit }'; }
def6() { lim 5 netstat -rn -f inet6 | awk '$1 == "default" && $3 !~ /I/ && $4 ~ /^(en|bridge)[0-9]+$/ { print $2 " " $4; exit }'; }
via() { # the interface for this address; empty = no route, "?" = no answer, which must not be mistaken for no route
  local out rc _
  for _ in 1 2 3; do
    out=$(lim 2 route -n get "$@" 2>/dev/null)
    rc=$?
    [ $rc = 142 ] || break
  done
  if [ $rc = 142 ]; then echo "?"; else echo "$out" | awk '$1 == "interface:" { print $2 }'; fi
}
on_tun() { # IPv4 goes through the TUN, and IPv6 has no way out
  local i
  if [ "$LINK" = 2 ]; then # the routes are WARP's: a different utun interface, and IPv6 through the same one or not at all
    i=$(via 1.1.1.1)
    case $i in "$IF" | "$TS_IF") return 1 ;; utun*) ;; *) return 1 ;; esac
    case $(via -inet6 2606:4700:4700::1111) in "" | lo0 | "$i") return 0 ;; *) return 1 ;; esac
  fi
  [ "$(via 1.1.1.1)" = $IF ] || return 1
  case $(via -inet6 2606:4700:4700::1111) in "" | lo0) return 0 ;; *) return 1 ;; esac
}
dns() { lim 5 scutil --dns | awk '$1 ~ /^nameserver/ { print $3 }' | sort -u; }
alive() { [ "$LINK" = 2 ] || running; } # WARP is not our process; whether it is alive shows from its routes
running() { [ -n "$CORE_PID" ] && jobs -rp | grep -qx "$CORE_PID"; }

# The core must be able to tell which app owns a connection from ANOTHER account; without that your own VPN traffic and Tailscale could end up in a
# loop. Proven first on 127.0.0.1, without a TUN: only curl is let through, so any answer at all means curl was recognized.
sees_apps() {
  local pid code=000 i
  mkdir -p "$RUN/check"
  cat >"$RUN/check/config.json" <<EOF
{"log-level":"silent","mode":"rule","allow-lan":false,"bind-address":"127.0.0.1","find-process-mode":"always","geo-auto-update":false,"dns":{"enable":false},
 "listeners":[{"name":"c","type":"mixed","listen":"127.0.0.1","port":$CHECK_PORT,"udp":false}],"rules":["PROCESS-NAME,curl,DIRECT","MATCH,REJECT"]}
EOF
  "$CORE" -d "$RUN/check" -f "$RUN/check/config.json" >/dev/null 2>&1 &
  pid=$!
  for i in 1 2 3 4 5 6; do
    sleep 0.5
    code=$(http -m 3 --socks5 "127.0.0.1:$CHECK_PORT" "http://127.0.0.1:$CHECK_PORT/")
    [ "${code:-000}" != 000 ] && break
  done
  kill "$pid" 2>/dev/null
  wait "$pid" 2>/dev/null
  [ "${code:-000}" != 000 ]
}

# ---------------------------------------------------------------- routes

# Only routes we really added are recorded, so somebody else's routes are never deleted. $1 = record file, the rest are route(8) arguments.
add_route() {
  local list=$1 out
  shift
  out=$(route -n add "$@" 2>&1)
  case $out in *"writing to"* | *xists*) return 1 ;; "add "*) ;; *) return 1 ;; esac
  echo "$*" >>"$RUN/$list"
}

drop_routes() {
  local line
  [ -f "$RUN/$1" ] || return 0
  while IFS= read -r line; do
    # shellcheck disable=SC2086  # each word is one argument, and the content only comes from add_route
    route -n delete ${line#-reject } >/dev/null 2>&1
  done <"$RUN/$1"
  rm -f "$RUN/$1"
}

# The strict-mode fence: reject routes that are wider than the TUN routes but narrower than the default route. While the TUN is up they are unused;
# as soon as the core dies and the TUN routes vanish, the kernel refuses the traffic instead of sending it through the router.
fence_up() {
  [ -f "$RUN/fence" ] && [ "$(wc -l <"$RUN/fence")" -eq 4 ] && return 0
  drop_routes fence
  add_route fence -reject -inet -net 0.0.0.0/1 127.0.0.1 && add_route fence -reject -inet -net 128.0.0.0/1 127.0.0.1 &&
    add_route fence -reject -inet6 -net ::/1 ::1 && add_route fence -reject -inet6 -net 8000::/1 ::1 && return 0
  drop_routes fence
  return 1
}

# Direct routes through the router for the VPN server in use (prevents a loop) and for private networks (so the fence does not stop them).
# One that is still in use is never withdrawn: a moment without it is enough to drop WARP and Tailscale, and recovery can take tens of seconds.
pass_up() {
  local line
  pass_list >"$RUN/pass.want"
  if [ -f "$RUN/pass" ]; then
    cp "$RUN/pass" "$RUN/pass.old"
    while IFS= read -r line; do
      grep -qxF -e "$line" "$RUN/pass.want" && continue
      # shellcheck disable=SC2086  # each word is one argument, and the content only comes from add_route
      route -n delete ${line#-reject } >/dev/null 2>&1
      grep -vxF -e "$line" "$RUN/pass" >"$RUN/pass.new"
      mv -f "$RUN/pass.new" "$RUN/pass"
    done <"$RUN/pass.old"
  fi
  while IFS= read -r line; do
    # One that is already recorded is still tried: macOS deletes its routes when the network goes away. If it is still there, route(8) refuses and nothing changes.
    # shellcheck disable=SC2086
    if [ -f "$RUN/pass" ] && grep -qxF -e "$line" "$RUN/pass"; then route -n add $line >/dev/null 2>&1; else add_route pass $line; fi
  done <"$RUN/pass.want"
  return 0
}

pass_list() { # one route per line, route(8) arguments
  local ip g4=${GW4% *} g6=${GW6% *}
  # IPv6 is refused by routes, not by the core: the core can only refuse AFTER it accepted a connection, so apps would think IPv6 works and not
  # fall back to IPv4. WARP carries IPv6 itself.
  [ "$LINK" = 2 ] || echo "-reject -inet6 -net 2000::/3 ::1"
  [ -z "$g6" ] || echo "-inet6 -ifscope ${GW6#* } default $g6" # for Tailscale and VPNs, which bind themselves to an interface
  if [ "$STRICT" = 1 ] && [ -n "$g4" ]; then
    # The fence also refuses connections bound to an interface, which is how the core, Tailscale and your VPN get out directly. A default route tied
    # to an interface is only used by such connections; normal apps still hit the fence.
    echo "-inet -ifscope ${GW4#* } default $g4"
    for ip in $NETS; do echo "-inet -net $ip $g4"; done
  fi
  # An open WARP connection is tied to the address it started from; if its route moves to the TUN it drops and needs over ten seconds to recover. Also while
  # another connection is selected, so that switching to WARP does not start from a dead connection.
  for ip in $WARP_NETS; do
    case $ip in
      *:*) [ -z "$g6" ] || echo "-inet6 -net $ip $g6" ;;
      *) [ -z "$g4" ] || echo "-inet -net $ip $g4" ;;
    esac
  done
  for ip in ${EP[@]+"${EP[@]}"}; do
    case $ip in
      *:*) [ -z "$g6" ] || echo "-inet6 -host $ip $g6" ;;
      *) [ -z "$g4" ] || echo "-inet -host $ip $g4" ;;
    esac
  done
}

# ---------------------------------------------------------------- core

# Order of the rules: first what must never enter the VPN; then all plain DNS to the internet, also from macOS and dnsmasq, is answered through the
# connection. Encrypted DNS (dnscrypt-proxy) follows the last rule. Seen on 2026-12-24: while both went out directly, the network operator redirected
# them. Other UDP goes through the connection when that is proven to carry it, otherwise it is refused, not leaked; the rest (IPv4; routes already refuse IPv6) goes to the selected connection. The only value from outside is the port number, which was checked.
write_config() {
  local udp=false no_udp='"NETWORK,UDP,REJECT", '
  [ "$LINK" = 1 ] && udp=true no_udp=""
  mkdir -p "$RUN/core"
  cat >"$RUN/config.json" <<EOF
{
  "log-level": "error", "mode": "rule", "ipv6": false, "allow-lan": false, "find-process-mode": "always", "geo-auto-update": false,
  "profile": {"store-selected": false, "store-fake-ip": false},
  "dns": {"enable": true, "ipv6": false, "enhanced-mode": "normal", "use-hosts": false, "use-system-hosts": false, "fake-ip-range": "172.31.233.1/30",
          "default-nameserver": ["1.1.1.1"], "nameserver": ["tcp://1.1.1.1#chosen", "tcp://9.9.9.9#chosen"]},
  "tun": {"enable": true, "stack": "gvisor", "device": "$IF", "auto-route": true, "auto-detect-interface": true, "dns-mode": "disabled", "dns-hijack": [],
          "disable-icmp-forwarding": true,
          "route-exclude-address": ["0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/3"]},
  "proxies": [{"name": "chosen", "type": "socks5", "server": "127.0.0.1", "port": $PORT, "udp": $udp}, {"name": "dns-out", "type": "dns"}],
  "rules": [
    "PROCESS-NAME,tailscaled,DIRECT", "PROCESS-NAME,io.tailscale.ipn.macsys.network-extension,DIRECT", "PROCESS-NAME,IPNExtension,DIRECT",
    "PROCESS-NAME,mihomo,DIRECT", "PROCESS-NAME,tor,DIRECT", "PROCESS-NAME,gost,DIRECT", "PROCESS-NAME,CloudflareWARP,DIRECT",
    "AND,((NETWORK,UDP),(DST-PORT,53)),dns-out",
    "PROCESS-NAME,mDNSResponder,DIRECT", "PROCESS-NAME,timed,DIRECT", $no_udp"MATCH,chosen"
  ]
}
EOF
}

core_up() {
  write_config
  "$CORE" -d "$RUN/core" -f "$RUN/config.json" >"$RUN/core.log" 2>&1 &
  CORE_PID=$!
}

core_down() {
  local i
  [ -n "$CORE_PID" ] || return 0
  kill "$CORE_PID" 2>/dev/null
  for i in 1 2 3 4 5 6 7 8 9 10; do running || break; sleep 0.3; done
  running && kill -9 "$CORE_PID" 2>/dev/null
  wait "$CORE_PID" 2>/dev/null
  CORE_PID=""
}

# Second safety switch for the trial: a separate process, so it still works when the main loop is stuck.
fuse_up() {
  local pid=$CORE_PID
  (sleep $((TRIAL + FUSE)); drop_routes fence; drop_routes pass; [ -z "$pid" ] || kill -9 "$pid") >/dev/null 2>&1 &
  FUSE_PID=$!
}
fuse_down() {
  [ -n "$FUSE_PID" ] && kill "$FUSE_PID" 2>/dev/null
  FUSE_PID=""
}

snapshot() { def4 >"$RUN/before.route4"; def6 >"$RUN/before.route6"; dns >"$RUN/before.dns"; }

compare() { # CHANGED = what differs from before it was turned on: "", "route", "dns", or "route dns"
  local i gw
  [ -f "$RUN/before.dns" ] || return 0
  for ((i = 0; i <= SETTLE; i++)); do
    CHANGED=""
    [ "$(def4)" = "$(cat "$RUN/before.route4")" ] && [ "$(def6)" = "$(cat "$RUN/before.route6")" ] || CHANGED=route
    # WARP's DNS only returns after `lab` has switched its mode, which happens after this.
    [ "$LINK" = 2 ] || [ "$(dns)" = "$(cat "$RUN/before.dns")" ] || CHANGED="${CHANGED:+$CHANGED }dns"
    [ -z "$CHANGED" ] && break
    [ "$i" -lt "$SETTLE" ] && sleep 1
  done
  gw=$(cut -d' ' -f1 "$RUN/before.route4")
  if [ -z "$(def4)" ] && [ -n "$gw" ]; then # the default route is gone altogether: put the recorded one back
    route -n add default "$gw" >/dev/null 2>&1
    log "rute bawaan dipasang lagi"
  fi
  [ -n "$CHANGED" ] && log "berbeda dari sebelum dinyalakan: $CHANGED"
  rm -f "$RUN/before.dns" "$RUN/before.route6" # this comparison only holds for one time being on
  return 0
}

# Turning on. Prints nothing; WHY = reason code when it fails. The fence and the direct routes come first, so there is no gap.
# dnscrypt-proxy holds one long connection; after the routes move that connection is dead and DNS stays silent for 10-20 seconds (measured 2026-12-24).
# It is only restarted through its owner's launchd; when it is not running, nothing is done.
fresh_dns() {
  local pid uid
  pid=$(pgrep -x dnscrypt-proxy | head -1)
  [ -n "$pid" ] || return 0
  uid=$(ps -o uid= -p "$pid" | tr -d ' ')
  case $uid in '' | 0 | *[!0-9]*) return 0 ;; esac
  lim 5 launchctl kickstart -k "gui/$uid/com.macminiops.doh" >/dev/null 2>&1
  return 0
}

rise() {
  local i d4 t0
  WHY=untrusted
  trusted || return 1
  d4=$(def4)
  WHY=no_network
  [ -n "$d4" ] || return 1
  if [ ! -f "$RUN/fence" ]; then
    WHY=other_vpn
    if [ "$LINK" != 2 ]; then
      for ((i = 0; i < AFTER_WARP; i++)); do [ "$(via 1.1.1.1)" = "${d4#* }" ] && break; status; sleep 0.5; done
      [ "$(via 1.1.1.1)" = "${d4#* }" ] || return 1
    fi
    snapshot
  fi
  WHY=process_unseen
  if [ "$LINK" != 2 ]; then sees_apps || return 1; fi
  GW4=$d4 GW6=$(def6) TS_IF=$(via 100.100.100.100)
  pass_up # before the fence, so that open WARP and Tailscale connections are never refused
  WHY=fence
  if [ "$STRICT" = 1 ]; then fence_up || return 1; fi
  WHY=dead
  [ "$LINK" = 2 ] || { WHY=tun_failed; core_up; }
  t0=$SECONDS
  for ((i = 0; LINK == 2 ? SECONDS - t0 < 40 : i < 40; i++)); do
    alive || return 1
    # WARP's routes can appear a few seconds before its tunnel forwards anything.
    on_tun && { [ "$LINK" != 2 ] || reach 3; } && break
    [ "$STATE" = starting ] && status # keep reporting while waiting for WARP
    sleep 0.5
  done
  on_tun || return 1
  WHY=tailscale_moved
  # Without Tailscale that address goes through the normal router, and the fence may close it.
  case $TS_IF in utun*) [ "$(via 100.100.100.100)" = "$TS_IF" ] || return 1 ;; esac
  [ "$STRICT" = 1 ] || drop_routes fence
  UP=1 BAD=0 GOOD=0 ANSWERS=true WHY=""
  fresh_dns
}

fall() { # only the core; the strict-mode fence stays up
  core_down
  UP=0
}

lower() {
  local was=$UP
  fuse_down
  fall
  drop_routes pass
  drop_routes fence
  [ $was = 0 ] || fresh_dns
}

finish() { # finish STATE REASON: everything is put back and it does not turn on again by itself
  rm -f "$RUN/kept"
  lower
  compare
  [ "$1/$PHASE" = failed/kept ] && KEPT=true
  PHASE="" LEFT=0
  to "$1" "$2"
  exit 0
}

# ---------------------------------------------------------------- main loop

probe() { # one test at a time, in the background, so the trial's time limit never waits for the network
  local r
  if [ -f "$RUN/probe" ]; then
    r=$(cat "$RUN/probe")
    rm -f "$RUN/probe"
    if [ "$r" = ok ]; then BAD=0 GOOD=$((GOOD + 1)) ANSWERS=true; else GOOD=0; [ "$BAD" = 0 ] && BAD=$SECONDS; fi
  fi
  [ $((T % PROBE_EVERY)) = 0 ] || return 0
  [ -n "$PROBE_PID" ] && jobs -rp | grep -qx "$PROBE_PID" && return 0
  (if reach; then echo ok; else echo bad; fi >"$RUN/probe.new"; mv -f "$RUN/probe.new" "$RUN/probe") &
  PROBE_PID=$!
}

retry() { # turning on again after the core died or failed: strict mode keeps trying while it holds traffic back, otherwise it gives up after three times
  CRASHES=$((CRASHES + 1))
  RETRY=$((T + (CRASHES > 5 ? 60 : 5)))
  if [ "$STRICT" = 1 ]; then
    if ! fence_up; then finish failed fence; fi
    to held "$1"
  elif [ $CRASHES -ge 3 ]; then
    finish failed "$1"
  else
    drop_routes pass # apps go out normally while waiting, also over IPv6
    to waiting "$1"
  fi
}

lost() { # WARP let go of its routes. It reconnects by itself; here we only hold traffic back (strict mode) or wait
  if [ "$STRICT" = 1 ]; then
    fence_up || finish failed fence
    fall
    ANSWERS=false GOOD=0
    to held dead
  else
    lower
    ANSWERS=false GOOD=0
    to waiting dead
  fi
}

not_up() { fall; if [ "$LINK" = 2 ] && [ "$WHY" = dead ]; then lost; else retry "$WHY"; fi; }

settle_kept() { # the state of a confirmed mode, after each step
  if [ $UP = 0 ]; then
    [ "$REASON" = dead ] && { [ $GOOD -ge 2 ] || return 0; } # wait for the connection to recover before turning on again
    [ $T -ge $RETRY ] || return 0
    if rise; then to on; else not_up; fi
  elif [ $BAD != 0 ] && [ $((SECONDS - BAD)) -ge "$GRACE" ] && [ "$STRICT" = 0 ]; then
    lower
    ANSWERS=false GOOD=0
    to waiting dead
  elif [ $BAD != 0 ] && [ "$STRICT" = 1 ]; then
    ANSWERS=false
    [ "$STATE" = held ] || to held dead
  else
    [ $T -gt $((RETRY + 120)) ] && CRASHES=0
    if [ "$STATE" != on ] && [ $BAD = 0 ]; then to on; fi
  fi
}

request() {
  case $R_ACT in
    off) NONCE=$R_NONCE; finish off stopped ;;
    confirm)
      [ "$PHASE" = trial ] || return 0
      NONCE=$R_NONCE PHASE=kept LEFT=0
      fuse_down
      save_kept
      to on
      ;;
    set)
      [ "$PHASE" = kept ] || return 0
      NONCE=$R_NONCE
      # Strict mode (old or new): the fence stays up during the whole switch, so no traffic slips through in between.
      if [ "$STRICT" = 1 ] || [ "$R_STRICT" = 1 ]; then fence_up || finish failed fence; fi
      fall
      if [ "$LINK" = 2 ] || [ "$R_LINK" = 2 ]; then to starting; fi # the routes change hands with WARP: this can take over ten seconds
      if [ "$LINK" = 2 ]; then AFTER_WARP=40; else AFTER_WARP=0; fi
      adopt
      save_kept
      BAD=0 GOOD=0 CRASHES=0 RETRY=0
      if rise; then to on; else not_up; fi
      ;;
  esac
}

loop() {
  local start=$SECONDS used
  T=0
  while :; do
    sleep 1
    T=$((T + 1))
    if take_request; then request; fi
    if [ "$PHASE" = trial ]; then
      used=$((SECONDS - start)) # the clock can go back, the loop count cannot: the larger one is used
      [ $T -gt $used ] && used=$T
      LEFT=$((TRIAL - used))
      [ $LEFT -gt 0 ] || finish off timeout
    fi
    if [ $UP = 1 ] && ! alive; then
      [ "$PHASE" = trial ] && finish failed crash
      CORE_PID="" UP=0
      retry crash
    fi
    if [ $((T % 5)) = 0 ] && [ $UP = 1 ]; then
      if ! on_tun && [ "$LINK" = 2 ]; then
        [ "$PHASE" = trial ] && finish failed dead
        lost
      elif ! on_tun; then # another VPN took over the routes
        [ "$PHASE" = trial ] && finish failed other_vpn
        fall
        retry other_vpn
      elif [ "$(def4)/$(def6)" != "$GW4/$GW6" ]; then # the network changed or dropped: the direct routes follow the new router, also when it is the same router again
        GW4=$(def4) GW6=$(def6)
        [ -z "$GW4" ] || pass_up
      fi
    fi
    probe
    if [ "$PHASE" = kept ]; then
      settle_kept
    elif [ $BAD != 0 ]; then
      ANSWERS=false # strict mode: keep holding traffic back until the trial ends
      [ "$STRICT" = 0 ] && [ $((SECONDS - BAD)) -ge "$GRACE" ] && finish failed dead
    fi
    [ $((T % 2)) = 0 ] && status
  done
}

# A main loop that gives no sign of life for HANG seconds is killed; launchd starts it again and a mode that was kept continues.
# Checked twice, so that a Mac that just woke from sleep is not mistaken for a stuck one.
watch_up() {
  (
    n=0
    while sleep "$((HANG / 9 + 1))"; do
      kill -0 $$ 2>/dev/null || exit 0
      if [ $(($(date +%s) - $(stat -f %m "$BOX/status.json"))) -gt "$HANG" ]; then n=$((n + 1)); else n=0; fi
      [ $n -ge 2 ] || continue
      log "macet lebih dari $HANG detik; dimulai ulang"
      kill -KILL $$
      exit 0
    done
  ) >/dev/null 2>&1 &
}

run() {
  local boot
  [ "$(id -u)" = 0 ] || { echo "harus dijalankan root (launchd)" >&2; exit 1; }
  root_only "$DIR" && root_only "$RUN" && root_only "$BOX" || exit 0
  # Stopped by launchd (shutdown, unload): put the network back, but do not forget the choice that was confirmed.
  trap 'lower; compare; LEFT=0; to off interrupted; exit 0' TERM INT HUP
  tail -n 300 "$DIR/events.log" >"$RUN/log.new" 2>/dev/null && cat "$RUN/log.new" >"$DIR/events.log"
  rm -f "$RUN/probe"
  touch "$BOX/status.json"
  watch_up
  # Routes do not survive a reboot, their records do. After a power cut an old record must not be mistaken for a fence that is still up.
  boot=$(sysctl -n kern.bootsessionuuid)
  [ "$(cat "$RUN/boot" 2>/dev/null)" = "$boot" ] || rm -f "$RUN/fence" "$RUN/pass" "$RUN/before.dns"
  echo "$boot" >"$RUN/boot"
  pkill -KILL -U 0 -x macpanel-tun # a process left over from before
  drop_routes pass
  if [ -f "$RUN/kept" ] && parse_request "$RUN/kept"; then
    adopt
    PHASE=kept
    [ "$STRICT" = 1 ] || drop_routes fence
  else
    rm -f "$RUN/kept"
    drop_routes fence
  fi
  if take_request; then
    case $R_ACT in
      off) NONCE=$R_NONCE; finish off stopped ;;
      trial)
        rm -f "$RUN/kept" # start from scratch; the old one must not turn on again when this trial fails
        drop_routes fence
        adopt
        NONCE=$R_NONCE PHASE=trial LEFT=$TRIAL
        to starting
        [ "$LINK" = 2 ] || reach || finish failed health
        rise || finish failed "$WHY"
        fuse_up
        through || finish failed no_internet
        fuse_down # counted again from here, so that the test itself does not eat into the trial time
        fuse_up
        to trial
        loop
        ;;
    esac
  fi
  if [ "$PHASE" = kept ]; then
    if [ "$STRICT" = 1 ]; then # the fence first: the checks in rise() take a few seconds
      [ -f "$RUN/fence" ] || snapshot
      fence_up || finish failed fence
      if rise; then to on; else not_up; fi
    else
      ANSWERS=false
      to waiting dead
    fi
    loop
  fi
  # Nothing was requested and nothing was confirmed: turn nothing on.
  case "$(cat "$BOX/status.json" 2>/dev/null)" in
    *'"state":"off"'* | *'"state":"failed"'*) ;;
    *) to off interrupted ;;
  esac
  exit 0
}

case "${1:-}" in
  run) run ;;
  check)
    [ "$(id -u)" = 0 ] || { echo "jalankan dengan sudo" >&2; exit 1; }
    trusted || { echo "GAGAL: kepemilikan atau isi berkas berubah; pasang ulang"; exit 1; }
    echo "OK: berkas milik root dan inti tidak berubah"
    sees_apps || { echo "GAGAL: macOS tidak memberi tahu aplikasi pemilik sambungan; mode ini tidak bisa dipakai dengan aman"; exit 1; }
    echo "OK: aplikasi pemilik sambungan dikenali"
    ;;
  *) sed -n 2,12p "$0"; exit 2 ;;
esac
