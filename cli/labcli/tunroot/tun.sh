#!/bin/bash
# MacPanel, mode "Semua aplikasi": satu-satunya program root-nya (selain inti mihomo yang dijalankannya).
#
# Tugasnya hanya: membuat antarmuka TUN, meneruskan semua aplikasi ke SATU port SOCKS milik panel di 127.0.0.1, dan mengembalikan
# semuanya. Bila WARP sendiri yang memegang rute (link 2), tidak ada TUN: tugasnya tinggal pagar mode ketat dan mengawasi rutenya. Program ini tidak memegang akun, password, atau alamat server; itu tetap di mihomo milik akun Anda.
#
# Masukan dari akun biasa hanya berkas box/request: foldernya milik root, jadi berkasnya tidak bisa diganti symlink atau pipa, dan isinya
# harus cocok seluruhnya dengan pola di parse_request. Selain itu tidak ada yang dibaca, apalagi dijalankan, dari folder yang bisa ditulis akun biasa.
#
# Dipanggil launchd:  tun.sh run     Pemeriksaan tanpa menyalakan apa pun:  sudo tun.sh check
set -u
export LC_ALL=C PATH="@PATH@" HOME=/var/root
unset BASH_ENV ENV CDPATH
umask 022

DIR="@DIR@"
RUN="$DIR/run"         # 0700, hanya root
BOX="$DIR/box"         # request (ditulis akun biasa), status.json (ditulis root)
CORE="$DIR/macpanel-tun"
IF=utun233
CHECK_PORT=40399       # port sementara untuk pemeriksaan; di luar jatah port koneksi
FUSE=@FUSE@            # detik tambahan sebelum pengaman kedua memutus sendiri
TRIAL=@TRIAL@          # detik; percobaan yang tidak dikonfirmasi berakhir sendiri
GRACE=@GRACE@          # detik koneksi boleh diam sebelum dianggap mati (sama dengan penjaga proxy sistem)
PROBE_EVERY=@PROBE@    # detik antara dua uji koneksi
SETTLE=@SETTLE@        # detik menunggu rute dan DNS kembali seperti semula
URLS="https://www.gstatic.com/generate_204 https://cp.cloudflare.com/generate_204"
NETS="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
WARP_PORT=40000
WARP_NETS="162.159.192.0/21 2606:4700:100::/46" # pintu masuk Cloudflare WARP, bukan situs

HANG=@HANG@            # detik tanpa kabar sebelum layanan ini dianggap macet

KEPT=false # yang gagal adalah mode yang sudah dipertahankan, bukan percobaan
AFTER_WARP=0 # WARP yang baru dilepas butuh beberapa detik untuk mencabut rutenya: berapa kali setengah detik ditunggu
LINK=0     # 0 = UDP ditolak, 1 = UDP ikut lewat koneksi, 2 = WARP memegang rute sendiri (TCP dan UDP)
PHASE="" STATE=off REASON="" PORT=0 STRICT=0 NONCE="" CHANGED="" SINCE=0
CORE_PID="" FUSE_PID="" PROBE_PID="" UP=0 GW4="" GW6="" TS_IF=""
WHY="" BAD=0 GOOD=0 ANSWERS=true CRASHES=0 RETRY=0 T=0 LEFT=0
EP=()

# Perintah sistem dengan batas waktu; kode 142 = kehabisan waktu. Terbukti 2026-12-24: `route -n get` menunggu jawaban kernel yang tidak pernah
# datang, dan seluruh layanan ikut berhenti.
lim() { /usr/bin/perl -e 'alarm shift; exec @ARGV or exit 127' "$@"; }

log() { echo "$(date '+%F %T') $*" >>"$DIR/events.log"; }

# ---------------------------------------------------------------- status

status() { # status.json diganti utuh; pembacanya tidak pernah melihat separuh isi
  cat >"$RUN/status.new" <<EOF
{"v":1,"state":"$STATE","reason":"$REASON","port":$PORT,"strict":$([ "$STRICT" = 1 ] && echo true || echo false),"answers":$ANSWERS,"left":$LEFT,"since":$SINCE,"beat":$(date +%s),"nonce":"$NONCE","changed":"$CHANGED","kept":$KEPT,"link":$LINK}
EOF
  chmod 644 "$RUN/status.new" && mv -f "$RUN/status.new" "$BOX/status.json"
}

to() { # to KEADAAN [ALASAN]
  if [ "$STATE/$REASON" != "$1/${2:-}" ]; then
    SINCE=$(date +%s)
    log "$1 ${2:-}"
  fi
  STATE=$1 REASON=${2:-}
  status
}

# ---------------------------------------------------------------- permintaan

valid_ip() { # hanya alamat publik: jalan langsung ke alamat pribadi atau tailnet akan membelokkan lalu lintas Tailscale ke router rumah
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
  else # IPv6 hanya bentuk penuh dan hanya alamat publik (2000::/3)
    [[ $1 =~ ^[23][0-9a-f]{3}(:[0-9a-f]{4}){7}$ ]]
  fi
}

# Bentuk berkas:  v2 <nonce> <detik> <aksi> <port> <ketat> <link>  lalu paling banyak 32 baris "ep <ip>", lalu "end".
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

take_request() { # 0 = ada permintaan baru yang sah dan segar
  local age
  head -c 4097 "$BOX/request" >"$RUN/req" 2>/dev/null || return 1
  [ -s "$RUN/req" ] || return 1
  cmp -s "$RUN/req" "$RUN/req.last" && return 1
  cp "$RUN/req" "$RUN/req.last"
  parse_request "$RUN/req" || return 1
  age=$(($(date +%s) - R_TIME))
  [ $age -ge -5 ] && [ $age -le 60 ] || return 1 # permintaan lama tidak boleh hidup lagi, misalnya sesudah Mac dimulai ulang
}

adopt() { PORT=$R_PORT STRICT=$R_STRICT LINK=$R_LINK EP=(${R_EP[@]+"${R_EP[@]}"}); }

save_kept() { # hanya sesudah percobaan dikonfirmasi; berkas inilah yang membuat mode ini menyala lagi saat boot
  { echo "v2 0000000000000000 1000000000 set $PORT $STRICT $LINK"; for ip in ${EP[@]+"${EP[@]}"}; do echo "ep $ip"; done; echo end; } >"$RUN/kept.new"
  mv -f "$RUN/kept.new" "$RUN/kept"
}

# ---------------------------------------------------------------- pemeriksaan

root_only() { [ ! -L "$1" ] && [ "$(stat -f %u "$1")" = 0 ] && [ $((0$(stat -f %Lp "$1") & 022)) = 0 ]; }

trusted() { # semua yang dijalankan root milik root, tidak bisa ditulis yang lain, dan intinya masih sama dengan saat dipasang
  local p want
  for p in "$DIR" "$RUN" "$BOX" "$CORE" "$DIR/tun.sh" "$DIR/core.sha256"; do root_only "$p" || return 1; done
  want=$(cat "$DIR/core.sha256")
  [ "$(shasum -a 256 "$CORE" | cut -d' ' -f1)" = "$want" ]
}

as_nobody() { sudo -n -u nobody "$@"; }
http() { as_nobody curl -q -s -o /dev/null -w '%{http_code}' "$@" 2>/dev/null; }
reach() {
  local u by=(--socks5-hostname "127.0.0.1:$PORT") # $1 = batas detik per alamat
  if [ "$LINK" = 2 ]; then
    on_tun || return 1 # tanpa rute WARP jawaban apa pun datang dari jalur biasa
    by=(--noproxy '*')
  fi
  for u in $URLS; do [ "$(http -m "${1:-6}" "${by[@]}" "$u")" = 204 ] && return 0; done
  return 1
}
through() { # tepat sesudah rute berpindah macOS menolak sambungan sesaat, jadi satu uji yang langsung gagal belum berarti apa-apa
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

# Tanda I = rute khusus antarmuka (juga yang ditambahkan pass_up); yang dicari di sini rute bawaan utama.
def4() { lim 5 netstat -rn -f inet | awk '$1 == "default" && $3 !~ /I/ && $4 ~ /^(en|bridge)[0-9]+$/ { print $2 " " $4; exit }'; }
def6() { lim 5 netstat -rn -f inet6 | awk '$1 == "default" && $3 !~ /I/ && $4 ~ /^(en|bridge)[0-9]+$/ { print $2 " " $4; exit }'; }
via() { # antarmuka untuk alamat ini; kosong = tidak ada rute, "?" = tidak terjawab, yang tidak boleh dikira tidak ada rute
  local out rc _
  for _ in 1 2 3; do
    out=$(lim 2 route -n get "$@" 2>/dev/null)
    rc=$?
    [ $rc = 142 ] || break
  done
  if [ $rc = 142 ]; then echo "?"; else echo "$out" | awk '$1 == "interface:" { print $2 }'; fi
}
on_tun() { # IPv4 lewat TUN, dan IPv6 tidak punya jalan keluar
  local i
  if [ "$LINK" = 2 ]; then # rute milik WARP: antarmuka utun lain, dan IPv6 lewat yang sama atau tidak ada
    i=$(via 1.1.1.1)
    case $i in "$IF" | "$TS_IF") return 1 ;; utun*) ;; *) return 1 ;; esac
    case $(via -inet6 2606:4700:4700::1111) in "" | lo0 | "$i") return 0 ;; *) return 1 ;; esac
  fi
  [ "$(via 1.1.1.1)" = $IF ] || return 1
  case $(via -inet6 2606:4700:4700::1111) in "" | lo0) return 0 ;; *) return 1 ;; esac
}
dns() { lim 5 scutil --dns | awk '$1 ~ /^nameserver/ { print $3 }' | sort -u; }
alive() { [ "$LINK" = 2 ] || running; } # WARP bukan proses kita; hidup matinya terlihat dari rutenya
running() { [ -n "$CORE_PID" ] && jobs -rp | grep -qx "$CORE_PID"; }

# Inti harus bisa mengenali aplikasi pemilik sambungan milik akun LAIN; tanpa itu lalu lintas VPN Anda sendiri dan Tailscale bisa masuk
# lingkaran. Dibuktikan dulu di 127.0.0.1, tanpa TUN: hanya curl yang boleh lewat, jadi jawaban apa pun berarti curl dikenali.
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

# ---------------------------------------------------------------- rute

# Hanya rute yang benar-benar kita tambahkan yang dicatat, supaya rute orang lain tidak pernah terhapus. $1 = berkas catatan, sisanya argumen route(8).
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
    # shellcheck disable=SC2086  # tiap kata adalah satu argumen, dan isinya hanya dari add_route
    route -n delete ${line#-reject } >/dev/null 2>&1
  done <"$RUN/$1"
  rm -f "$RUN/$1"
}

# Pagar mode ketat: rute penolak yang lebih umum daripada rute TUN tetapi lebih khusus daripada rute bawaan. Selama TUN hidup ia tidak terpakai;
# begitu inti mati dan rute TUN hilang, kernel langsung menolak lalu lintas alih-alih mengirimnya lewat router.
fence_up() {
  [ -f "$RUN/fence" ] && [ "$(wc -l <"$RUN/fence")" -eq 4 ] && return 0
  drop_routes fence
  add_route fence -reject -inet -net 0.0.0.0/1 127.0.0.1 && add_route fence -reject -inet -net 128.0.0.0/1 127.0.0.1 &&
    add_route fence -reject -inet6 -net ::/1 ::1 && add_route fence -reject -inet6 -net 8000::/1 ::1 && return 0
  drop_routes fence
  return 1
}

# Jalan langsung lewat router untuk server VPN yang dipakai (cegah lingkaran) dan jaringan pribadi (supaya tidak ikut kena pagar).
# Yang masih dipakai tidak pernah dicabut: sekejap tanpa jalan cukup untuk memutus WARP dan Tailscale, dan pulihnya bisa puluhan detik.
pass_up() {
  local line
  pass_list >"$RUN/pass.want"
  if [ -f "$RUN/pass" ]; then
    cp "$RUN/pass" "$RUN/pass.old"
    while IFS= read -r line; do
      grep -qxF -e "$line" "$RUN/pass.want" && continue
      # shellcheck disable=SC2086  # tiap kata adalah satu argumen, dan isinya hanya dari add_route
      route -n delete ${line#-reject } >/dev/null 2>&1
      grep -vxF -e "$line" "$RUN/pass" >"$RUN/pass.new"
      mv -f "$RUN/pass.new" "$RUN/pass"
    done <"$RUN/pass.old"
  fi
  while IFS= read -r line; do
    # Yang sudah tercatat tetap dicoba: macOS menghapus rutenya saat jaringan hilang. Bila masih ada, route(8) menolak dan tidak ada yang berubah.
    # shellcheck disable=SC2086
    if [ -f "$RUN/pass" ] && grep -qxF -e "$line" "$RUN/pass"; then route -n add $line >/dev/null 2>&1; else add_route pass $line; fi
  done <"$RUN/pass.want"
  return 0
}

pass_list() { # satu rute per baris, argumen route(8)
  local ip g4=${GW4% *} g6=${GW6% *}
  # IPv6 ditolak oleh rute, bukan oleh inti: inti baru bisa menolak SESUDAH sambungan diterima, sehingga aplikasi mengira IPv6 jalan dan tidak
  # beralih ke IPv4. WARP membawa IPv6 sendiri.
  [ "$LINK" = 2 ] || echo "-reject -inet6 -net 2000::/3 ::1"
  [ -z "$g6" ] || echo "-inet6 -ifscope ${GW6#* } default $g6" # untuk Tailscale dan VPN, yang mengikat diri ke antarmuka
  if [ "$STRICT" = 1 ] && [ -n "$g4" ]; then
    # Pagar juga menolak sambungan yang diikat ke antarmuka: inti, Tailscale, dan VPN Anda memakai cara itu untuk keluar langsung. Rute bawaan
    # khusus antarmuka hanya dipakai sambungan seperti itu; aplikasi biasa tetap kena pagar.
    echo "-inet -ifscope ${GW4#* } default $g4"
    for ip in $NETS; do echo "-inet -net $ip $g4"; done
  fi
  # Sambungan WARP yang sudah terbuka terikat ke alamat asalnya; bila rutenya pindah ke TUN, ia putus dan butuh belasan detik untuk pulih. Juga
  # selama koneksi lain yang dipilih, supaya pindah ke WARP tidak dimulai dari sambungan yang mati.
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

# ---------------------------------------------------------------- inti

# Urutan aturan: yang tidak boleh masuk VPN dulu; lalu semua DNS biasa ke internet, juga milik macOS dan dnsmasq, dijawab lewat koneksi. DNS
# terenkripsi (dnscrypt-proxy) ikut aturan terakhir. Terbukti 2026-12-24: selama keduanya jalan langsung, operator jaringan membelokkannya. UDP lain
# ikut lewat koneksi bila terbukti membawanya, selain itu ditolak, bukan dibocorkan; sisanya (IPv4; IPv6 sudah ditolak rute) ke koneksi yang dipilih. Satu-satunya nilai dari luar adalah nomor port yang sudah diperiksa.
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

# Pengaman kedua untuk percobaan: proses terpisah, jadi tetap bekerja walau putaran utama macet.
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

compare() { # CHANGED = apa yang berbeda dari sebelum dinyalakan: "", "route", "dns", atau "route dns"
  local i gw
  [ -f "$RUN/before.dns" ] || return 0
  for ((i = 0; i <= SETTLE; i++)); do
    CHANGED=""
    [ "$(def4)" = "$(cat "$RUN/before.route4")" ] && [ "$(def6)" = "$(cat "$RUN/before.route6")" ] || CHANGED=route
    # DNS milik WARP baru kembali sesudah `lab` memindahkan modenya, yaitu setelah ini.
    [ "$LINK" = 2 ] || [ "$(dns)" = "$(cat "$RUN/before.dns")" ] || CHANGED="${CHANGED:+$CHANGED }dns"
    [ -z "$CHANGED" ] && break
    [ "$i" -lt "$SETTLE" ] && sleep 1
  done
  gw=$(cut -d' ' -f1 "$RUN/before.route4")
  if [ -z "$(def4)" ] && [ -n "$gw" ]; then # rute bawaan hilang sama sekali: pasang lagi yang tercatat
    route -n add default "$gw" >/dev/null 2>&1
    log "rute bawaan dipasang lagi"
  fi
  [ -n "$CHANGED" ] && log "berbeda dari sebelum dinyalakan: $CHANGED"
  rm -f "$RUN/before.dns" "$RUN/before.route6" # pembanding hanya berlaku untuk satu kali menyala
  return 0
}

# Menyalakan. Mencetak tidak ada; WHY = kode alasan bila gagal. Pagar dan jalan langsung lebih dulu, supaya tidak ada celah.
# dnscrypt-proxy memegang satu sambungan panjang; sesudah rutenya pindah sambungan itu mati dan DNS diam 10-20 detik (terukur 2026-12-24).
# Hanya dimulai ulang lewat launchd milik penggunanya; bila tidak berjalan, tidak ada yang dilakukan.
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
  pass_up # sebelum pagar, supaya sambungan WARP dan Tailscale yang sudah terbuka tidak sempat ditolak
  WHY=fence
  if [ "$STRICT" = 1 ]; then fence_up || return 1; fi
  WHY=dead
  [ "$LINK" = 2 ] || { WHY=tun_failed; core_up; }
  t0=$SECONDS
  for ((i = 0; LINK == 2 ? SECONDS - t0 < 40 : i < 40; i++)); do
    alive || return 1
    # Rute WARP bisa muncul beberapa detik sebelum terowongannya meneruskan apa pun.
    on_tun && { [ "$LINK" != 2 ] || reach 3; } && break
    [ "$STATE" = starting ] && status # tetap memberi kabar selama menunggu WARP
    sleep 0.5
  done
  on_tun || return 1
  WHY=tailscale_moved
  # Tanpa Tailscale alamat itu lewat router biasa, dan pagar boleh menutupnya.
  case $TS_IF in utun*) [ "$(via 100.100.100.100)" = "$TS_IF" ] || return 1 ;; esac
  [ "$STRICT" = 1 ] || drop_routes fence
  UP=1 BAD=0 GOOD=0 ANSWERS=true WHY=""
  fresh_dns
}

fall() { # hanya inti; pagar mode ketat tetap berdiri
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

finish() { # finish KEADAAN ALASAN: semua dikembalikan dan tidak menyala lagi sendiri
  rm -f "$RUN/kept"
  lower
  compare
  [ "$1/$PHASE" = failed/kept ] && KEPT=true
  PHASE="" LEFT=0
  to "$1" "$2"
  exit 0
}

# ---------------------------------------------------------------- putaran utama

probe() { # satu uji pada satu waktu, di latar, supaya batas waktu percobaan tidak pernah menunggu jaringan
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

retry() { # menyala lagi sesudah inti mati atau gagal: mode ketat terus mencoba sambil menahan, selain itu menyerah sesudah tiga kali
  CRASHES=$((CRASHES + 1))
  RETRY=$((T + (CRASHES > 5 ? 60 : 5)))
  if [ "$STRICT" = 1 ]; then
    if ! fence_up; then finish failed fence; fi
    to held "$1"
  elif [ $CRASHES -ge 3 ]; then
    finish failed "$1"
  else
    drop_routes pass # aplikasi keluar biasa selama menunggu, termasuk lewat IPv6
    to waiting "$1"
  fi
}

lost() { # WARP melepas rutenya. Ia menyambung lagi sendiri; di sini hanya ditahan (mode ketat) atau ditunggu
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

settle_kept() { # keadaan mode yang sudah dikonfirmasi, sesudah tiap langkah
  if [ $UP = 0 ]; then
    [ "$REASON" = dead ] && { [ $GOOD -ge 2 ] || return 0; } # menunggu koneksi pulih sebelum dinyalakan lagi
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
      # Mode ketat (lama atau baru): pagar berdiri sepanjang pergantian, jadi tidak ada lalu lintas yang lolos di tengahnya.
      if [ "$STRICT" = 1 ] || [ "$R_STRICT" = 1 ]; then fence_up || finish failed fence; fi
      fall
      if [ "$LINK" = 2 ] || [ "$R_LINK" = 2 ]; then to starting; fi # rute berpindah tangan dengan WARP: bisa belasan detik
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
      used=$((SECONDS - start)) # jam bisa mundur, hitungan putaran tidak: yang lebih besar yang dipakai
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
      elif ! on_tun; then # VPN lain mengambil alih rutenya
        [ "$PHASE" = trial ] && finish failed other_vpn
        fall
        retry other_vpn
      elif [ "$(def4)/$(def6)" != "$GW4/$GW6" ]; then # pindah atau putus jaringan: jalan langsung mengikuti router yang baru, juga bila kembali ke router yang sama
        GW4=$(def4) GW6=$(def6)
        [ -z "$GW4" ] || pass_up
      fi
    fi
    probe
    if [ "$PHASE" = kept ]; then
      settle_kept
    elif [ $BAD != 0 ]; then
      ANSWERS=false # mode ketat: tetap menahan sampai batas waktu percobaan
      [ "$STRICT" = 0 ] && [ $((SECONDS - BAD)) -ge "$GRACE" ] && finish failed dead
    fi
    [ $((T % 2)) = 0 ] && status
  done
}

# Putaran utama yang tidak memberi kabar selama HANG detik dimatikan; launchd menyalakannya lagi dan mode yang sudah dipertahankan dilanjutkan.
# Diperiksa dua kali, supaya Mac yang baru bangun dari tidur tidak dikira macet.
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
  # Dimatikan launchd (shutdown, bongkar): kembalikan jaringan, tetapi jangan lupakan pilihan yang sudah dikonfirmasi.
  trap 'lower; compare; LEFT=0; to off interrupted; exit 0' TERM INT HUP
  tail -n 300 "$DIR/events.log" >"$RUN/log.new" 2>/dev/null && cat "$RUN/log.new" >"$DIR/events.log"
  rm -f "$RUN/probe"
  touch "$BOX/status.json"
  watch_up
  # Rute tidak bertahan melewati reboot, catatannya bertahan. Sesudah mati listrik catatan lama tidak boleh dikira pagar yang masih berdiri.
  boot=$(sysctl -n kern.bootsessionuuid)
  [ "$(cat "$RUN/boot" 2>/dev/null)" = "$boot" ] || rm -f "$RUN/fence" "$RUN/pass" "$RUN/before.dns"
  echo "$boot" >"$RUN/boot"
  pkill -KILL -U 0 -x macpanel-tun # sisa proses sebelumnya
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
        rm -f "$RUN/kept" # mulai dari awal; yang lama tidak boleh menyala lagi bila percobaan ini gagal
        drop_routes fence
        adopt
        NONCE=$R_NONCE PHASE=trial LEFT=$TRIAL
        to starting
        [ "$LINK" = 2 ] || reach || finish failed health
        rise || finish failed "$WHY"
        fuse_up
        through || finish failed no_internet
        fuse_down # dihitung lagi dari sini, supaya lamanya pengujian tidak memotong waktu percobaan
        fuse_up
        to trial
        loop
        ;;
    esac
  fi
  if [ "$PHASE" = kept ]; then
    if [ "$STRICT" = 1 ]; then # pagar paling dulu: pemeriksaan di rise() makan beberapa detik
      [ -f "$RUN/fence" ] || snapshot
      fence_up || finish failed fence
      if rise; then to on; else not_up; fi
    else
      ANSWERS=false
      to waiting dead
    fi
    loop
  fi
  # Tidak ada yang diminta dan tidak ada yang dikonfirmasi: tidak menyalakan apa pun.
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
