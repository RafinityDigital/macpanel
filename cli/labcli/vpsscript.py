"""Pembuat dua perintah tempel untuk "VPS sendiri": penyiapan dan pembatalan. Murni teks: tidak menjalankan apa pun.

Aturan keluaran (dijaga tes):
- Satu perintah: `sudo bash` dengan heredoc ber-kutip, jadi shell pengguna tidak mengembangkan isinya. Isi dibungkus main() supaya tempelan yang
  terpotong tidak menjalankan apa pun, dan `</dev/null` supaya program di dalamnya tidak memakan sisa skrip.
- ASCII saja, tanpa tab (memicu pelengkapan saat ditempel) dan tanpa tanda seru (ekspansi riwayat bash).
- Tidak mengunduh apa pun dan tidak mengubah sshd_config atau aturan firewall lain.
- Setiap nilai dari luar divalidasi dengan pola ketat DAN dikutip dengan shlex.quote.
"""

import re
import shlex

from labcli.proxysrc import SourceError, check_host

DEFAULT_USER = "macpanel-proxy"
MARK = "MacPanel-proxy"  # kolom komentar akun: hanya akun bertanda ini yang boleh diubah atau dihapus
TABLE = "macpanel_proxy"
VPS_USER_RE = re.compile(r"macpanel-[a-z0-9]{1,20}")  # sengaja sempit: nama akun yang sudah ada (root, ubuntu) tidak bisa terpilih
PUBKEY_RE = re.compile(r"ssh-ed25519 [A-Za-z0-9+/]{68}(?: [A-Za-z0-9._@-]{1,64})?")
RESULT_RE = re.compile(r"MACPANEL-PROXY v1 user=(macpanel-[a-z0-9]{1,20}) port=(-|[0-9]{1,5}(?:,[0-9]{1,5}){0,7}) hostkey=(SHA256:[A-Za-z0-9+/]{43})(?![A-Za-z0-9+/=])")
LANGS = ("id", "en")

# Teks di dalam skrip. Tanpa kutip ganda, dolar, backtick, garis miring terbalik, atau tanda seru (dijaga tes): sebagian masuk ke echo "...".
TEXT = {
    "id": {
        "title": "MacPanel: siapkan VPS ini sebagai sumber proxy.",
        "about": "Aman dijalankan ulang. Tidak mengunduh apa pun, tidak mengubah sshd_config atau firewall yang ada.",
        "s_check": "1. Periksa dulu. Bila ada yang kurang, berhenti sebelum mengubah apa pun.",
        "s_rules": "2. Aturan jaringan: hanya berlaku untuk akun proxy, di tabel nftables sendiri.",
        "s_user": "3. Akun khusus: tanpa sudo, tanpa password, tanpa shell.",
        "s_load": "4. Pasang pembatas dan muat lagi setiap VPS menyala.",
        "s_key": "5. Izinkan kunci Mac, hanya untuk penerusan port. Dilakukan terakhir, setelah pembatas aktif.",
        "s_sshd": "6. Periksa pembatasan di sshd. Hanya memberi tahu, tidak mengubah.",
        "star": "password '*' = tidak ada password yang cocok, tetapi akun tidak dianggap terkunci oleh sshd",
        "r_head": "Dibuat oleh MacPanel. Hanya menyentuh lalu lintas akun proxy.",
        "r_dns": "DNS: hanya ke resolver VPS ini",
        "r_own": "alamat VPS ini sendiri, termasuk 127.0.0.1",
        "r_priv": "jaringan pribadi, tailnet, metadata cloud, multicast",
        "e_root": "jalankan sebagai root atau dengan sudo.",
        "e_tool": "program ini tidak ditemukan:",
        "e_nft": "nft tidak ada. Pasang paket nftables, lalu tempel lagi. Belum ada yang diubah.",
        "e_systemd": "VPS ini tidak memakai systemd. Belum ada yang diubah.",
        "e_hostkey": "sshd tidak punya kunci host ED25519. Belum ada yang diubah.",
        "e_rules": "kernel atau nft di VPS ini menolak aturan pembatas. Belum ada yang diubah.",
        "e_foreign": "akun ini sudah ada dan bukan buatan MacPanel, jadi tidak disentuh:",
        "e_groups": "akun ini anggota grup lain, padahal seharusnya tidak:",
        "e_user": "akun gagal dibuat:",
        "e_load": "pembatas jaringan gagal dimuat. Kunci Mac tidak dipasang.",
        "e_link": "folder .ssh atau authorized_keys berupa symlink, tidak disentuh:",
        "e_keyopts": "kunci ini sudah ada dengan opsi lain. Hapus baris itu dulu di:",
        "w_sshd": "pengaturan sshd tidak terbaca. Bila kunci ditolak, periksa AllowUsers dan AllowTcpForwarding.",
        "w_allowusers": "AllowUsers di sshd belum memuat akun ini. Tambahkan sendiri, lalu muat ulang sshd:",
        "w_allowgroups": "AllowGroups di sshd belum memuat grup akun ini. Tambahkan sendiri, lalu muat ulang sshd:",
        "w_deny": "DenyUsers atau DenyGroups di sshd melarang akun ini:",
        "w_forward": "sshd melarang penerusan port (AllowTcpForwarding atau DisableForwarding).",
        "w_pubkey": "sshd mematikan login dengan kunci (PubkeyAuthentication).",
        "w_keysfile": "AuthorizedKeysFile di sshd tidak memakai .ssh/authorized_keys.",
        "warning": "PERHATIAN",
        "done": "Selesai. Salin baris di bawah ini ke MacPanel:",
        "u_title": "MacPanel: batalkan penyiapan proxy di VPS ini.",
        "u_about": "Menghapus akun proxy (berikut semua kuncinya), aturan nftables, dan unit systemd. Yang lain tidak disentuh.",
        "u_key": "Kunci dicabut lebih dulu, supaya Mac tidak bisa tersambung lagi selama proses ini.",
        "u_fail": "akun gagal dihapus. Pembatas jaringan dibiarkan aktif. Coba lagi:",
        "u_done": "Selesai. Akun proxy, aturan, dan unit sudah dihapus.",
    },
    "en": {
        "title": "MacPanel: prepare this VPS as a proxy source.",
        "about": "Safe to run again. Downloads nothing, does not change sshd_config or your existing firewall.",
        "s_check": "1. Check first. If something is missing, stop before changing anything.",
        "s_rules": "2. Network rules: only for the proxy account, in a separate nftables table.",
        "s_user": "3. Dedicated account: no sudo, no password, no shell.",
        "s_load": "4. Load the limits now and at every boot.",
        "s_key": "5. Allow the key from the Mac, for port forwarding only. Done last, once the limits are active.",
        "s_sshd": "6. Look for restrictions in sshd. Only reports, changes nothing.",
        "star": "password '*' = no password matches, yet sshd does not treat the account as locked",
        "r_head": "Made by MacPanel. Only touches traffic of the proxy account.",
        "r_dns": "DNS: only to the resolvers of this VPS",
        "r_own": "addresses of this VPS itself, including 127.0.0.1",
        "r_priv": "private networks, tailnet, cloud metadata, multicast",
        "e_root": "run this as root or with sudo.",
        "e_tool": "this program was not found:",
        "e_nft": "nft is missing. Install the nftables package, then paste again. Nothing was changed.",
        "e_systemd": "this VPS does not use systemd. Nothing was changed.",
        "e_hostkey": "sshd has no ED25519 host key. Nothing was changed.",
        "e_rules": "the kernel or nft on this VPS refused the limits. Nothing was changed.",
        "e_foreign": "this account already exists and was not made by MacPanel, so it was left alone:",
        "e_groups": "this account belongs to other groups, which it should not:",
        "e_user": "could not create the account:",
        "e_load": "the network limits could not be loaded. The key from the Mac was not installed.",
        "e_link": "the .ssh folder or authorized_keys is a symlink, left alone:",
        "e_keyopts": "this key is already there with other options. Remove that line first in:",
        "w_sshd": "could not read the sshd settings. If the key is refused, check AllowUsers and AllowTcpForwarding.",
        "w_allowusers": "AllowUsers in sshd does not list this account. Add it yourself, then reload sshd:",
        "w_allowgroups": "AllowGroups in sshd does not list the group of this account. Add it yourself, then reload sshd:",
        "w_deny": "DenyUsers or DenyGroups in sshd forbids this account:",
        "w_forward": "sshd forbids port forwarding (AllowTcpForwarding or DisableForwarding).",
        "w_pubkey": "sshd has key login turned off (PubkeyAuthentication).",
        "w_keysfile": "AuthorizedKeysFile in sshd does not use .ssh/authorized_keys.",
        "warning": "ATTENTION",
        "done": "Done. Copy the line below into MacPanel:",
        "u_title": "MacPanel: undo the proxy setup on this VPS.",
        "u_about": "Removes the proxy account (with all its keys), the nftables rules and the systemd unit. Nothing else is touched.",
        "u_key": "The keys go first, so the Mac cannot reconnect while this runs.",
        "u_fail": "could not remove the account. The network limits stay active. Try again:",
        "u_done": "Done. The proxy account, rules and unit are gone.",
    },
}

SETUP = r"""$(command -v sudo) bash <<'MACPANEL_SETUP'
# @@title@@
# @@about@@
main() {
  set -euf
  umask 022
  PATH=/usr/sbin:/usr/bin:/sbin:/bin
  LC_ALL=C
  export PATH LC_ALL

  puser=@@USER@@
  pubkey=@@PUBKEY@@
  vps_host=@@HOST@@
  mark=@@MARK@@
  conf_dir=/etc/macpanel-proxy
  unit=macpanel-proxy-firewall.service
  warned=

  stop() { echo "MacPanel: $*" >&2; exit 1; }
  warn() { warned="$warned  - $*
"; }

  # @@s_check@@
  [ "$(id -u)" = 0 ] || stop "@@e_root@@"
  command -v nft >/dev/null || stop "@@e_nft@@"
  for tool in awk cut getent grep install sort sshd ssh-keygen systemctl tail useradd usermod; do
    command -v "$tool" >/dev/null || stop "@@e_tool@@ $tool"
  done
  [ -d /run/systemd/system ] || stop "@@e_systemd@@"
  nologin=/usr/sbin/nologin
  [ -x "$nologin" ] || nologin=/sbin/nologin
  [ -x "$nologin" ] || stop "@@e_tool@@ nologin"

  read_sshd() { sshd_conf=$(sshd -T -C "user=$puser,host=macpanel,addr=127.0.0.1" 2>/dev/null) || sshd_conf=; }
  sshd_value() { printf '%s\n' "$sshd_conf" | awk -v key="$1" '$1 == key { $1 = ""; print }'; }
  read_sshd
  fingerprint=
  for key in $(sshd_value hostkey) /etc/ssh/ssh_host_ed25519_key; do
    if [ -z "$fingerprint" ] && [ -r "$key.pub" ]; then
      fingerprint=$(ssh-keygen -l -E sha256 -f "$key.pub" | awk '$NF == "(ED25519)" { print $2 }')
    fi
  done
  [ -n "$fingerprint" ] || stop "@@e_hostkey@@"

  # @@s_rules@@
  deny="reject with icmpx type admin-prohibited"
  addr_rules() {
    while read -r ip; do
      for action in "$@"; do
        case $ip in
          "" | *[^0-9a-fA-F.:]*) ;;
          *:*) echo "    ip6 daddr $ip $action" ;;
          *.*.*.*) echo "    ip daddr $ip $action" ;;
        esac
      done
    done
  }
  resolvers() { echo 127.0.0.53; awk '$1 == "nameserver" { print $2 }' /etc/resolv.conf || true; }
  dns_rules=$(resolvers | sort -u | addr_rules "udp dport 53 accept" "tcp dport 53 accept")
  own_rules=$(getent ahosts "$vps_host" | awk '{ print $1 }' | sort -u | addr_rules "$deny")
  rules() {
    cat <<RULES
# @@r_head@@
add table inet @@TABLE@@
delete table inet @@TABLE@@
table inet @@TABLE@@ {
  chain output {
    type filter hook output priority 0; policy accept;
    meta skuid $1 jump proxy_user
  }
  chain proxy_user {
    ct state established,related accept
    # @@r_dns@@
$dns_rules
    # @@r_own@@
    fib daddr type local $deny
$own_rules
    # @@r_priv@@
    ip daddr { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4 } $deny
    ip6 daddr { ::1, fc00::/7, fe80::/10, ff00::/8 } $deny
  }
}
RULES
  }
  rules 65534 | nft -c -f - || stop "@@e_rules@@"

  # @@s_user@@
  entry=$(getent passwd "$puser") || entry=
  if [ -z "$entry" ]; then
    useradd --system --user-group --create-home --home-dir "/home/$puser" --shell "$nologin" --comment "$mark" "$puser" || stop "@@e_user@@ $puser"
    entry=$(getent passwd "$puser") || stop "@@e_user@@ $puser"
  fi
  [ "$(echo "$entry" | cut -d: -f5)" = "$mark" ] || stop "@@e_foreign@@ $puser"
  group=$(id -gn "$puser")
  [ "$(id -Gn "$puser")" = "$puser" ] || stop "@@e_groups@@ $puser"
  # @@star@@
  usermod --shell "$nologin" --password '*' "$puser"
  uid=$(id -u "$puser")
  [ "$uid" -gt 0 ] || stop "@@e_foreign@@ $puser"

  # @@s_load@@
  install -d -m 755 "$conf_dir"
  rules "$uid" > "$conf_dir/rules.nft.new"
  nft -c -f "$conf_dir/rules.nft.new" || stop "@@e_load@@"
  mv -f "$conf_dir/rules.nft.new" "$conf_dir/rules.nft"
  nft_bin=$(command -v nft)
  cat > "/etc/systemd/system/$unit" <<UNIT
[Unit]
Description=MacPanel: outbound limits for $puser
DefaultDependencies=no
Wants=network-pre.target
Before=network-pre.target shutdown.target
Conflicts=shutdown.target
After=nftables.service
PartOf=nftables.service
ReloadPropagatedFrom=nftables.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$nft_bin -f $conf_dir/rules.nft
ExecReload=$nft_bin -f $conf_dir/rules.nft

[Install]
WantedBy=sysinit.target
UNIT
  systemctl daemon-reload
  systemctl --quiet enable "$unit" || stop "@@e_load@@"
  systemctl restart "$unit" || stop "@@e_load@@"
  nft list chain inet @@TABLE@@ proxy_user >/dev/null || stop "@@e_load@@"

  # @@s_key@@
  ssh_dir=$(echo "$entry" | cut -d: -f6)/.ssh
  keys=$ssh_dir/authorized_keys
  if [ -L "$ssh_dir" ] || [ -L "$keys" ]; then stop "@@e_link@@ $ssh_dir"; fi
  install -d -m 700 -o "$puser" -g "$group" "$ssh_dir"
  touch "$keys"
  line="restrict,port-forwarding,permitlisten=\"127.0.0.1:1\",command=\"/bin/false\" $pubkey"
  if grep -qxF -- "$line" "$keys"; then
    :
  else
    if grep -qF -- "$(echo "$pubkey" | cut -d' ' -f2)" "$keys"; then stop "@@e_keyopts@@ $keys"; fi
    if [ -n "$(tail -c 1 "$keys")" ]; then echo >> "$keys"; fi
    printf '%s\n' "$line" >> "$keys"
  fi
  chown "$puser:$group" "$keys"
  chmod 600 "$keys"
  if command -v restorecon >/dev/null; then restorecon -R "$ssh_dir" || true; fi

  # @@s_sshd@@
  listed() {
    name=$1
    shift
    for pattern in "$@"; do
      case $name in ${pattern%%@*}) echo yes; return ;; esac
    done
    echo no
  }
  read_sshd
  if [ -z "$sshd_conf" ]; then
    warn "@@w_sshd@@"
  else
    allow=$(sshd_value allowusers)
    if [ -n "$allow" ] && [ "$(listed "$puser" $allow)" = no ]; then warn "@@w_allowusers@@ $puser"; fi
    allow=$(sshd_value allowgroups)
    if [ -n "$allow" ] && [ "$(listed "$group" $allow)" = no ]; then warn "@@w_allowgroups@@ $group"; fi
    case "$(listed "$puser" $(sshd_value denyusers)) $(listed "$group" $(sshd_value denygroups))" in *yes*) warn "@@w_deny@@ $puser" ;; esac
    case "$(sshd_value allowtcpforwarding)/$(sshd_value disableforwarding)" in *no/* | *remote/* | */*yes) warn "@@w_forward@@" ;; esac
    case "$(sshd_value pubkeyauthentication)" in *no) warn "@@w_pubkey@@" ;; esac
    case "$(sshd_value authorizedkeysfile) " in *" .ssh/authorized_keys "* | *" %h/.ssh/authorized_keys "*) ;; *) warn "@@w_keysfile@@" ;; esac
  fi
  ports=$(sshd_value port | awk '{ printf "%s%s", sep, $1; sep = "," }')

  if [ -n "$warned" ]; then printf '\n@@warning@@:\n%s' "$warned"; fi
  printf '\n%s\n\n' "@@done@@"
  echo "MACPANEL-PROXY v1 user=$puser port=${ports:--} hostkey=$fingerprint"
}
main </dev/null
MACPANEL_SETUP
"""

UNDO = r"""$(command -v sudo) bash <<'MACPANEL_UNDO'
# @@u_title@@
# @@u_about@@
main() {
  set -euf
  PATH=/usr/sbin:/usr/bin:/sbin:/bin
  export PATH
  puser=@@USER@@
  mark=@@MARK@@
  unit=macpanel-proxy-firewall.service

  stop() { echo "MacPanel: $*" >&2; exit 1; }
  [ "$(id -u)" = 0 ] || stop "@@e_root@@"

  entry=$(getent passwd "$puser") || entry=
  if [ -n "$entry" ]; then
    [ "$(echo "$entry" | cut -d: -f5)" = "$mark" ] || stop "@@e_foreign@@ $puser"
    # @@u_key@@
    rm -f "$(echo "$entry" | cut -d: -f6)/.ssh/authorized_keys"
    pkill -KILL -u "$puser" || true
    sleep 1
    userdel --remove "$puser" || true
    if getent passwd "$puser" >/dev/null; then stop "@@u_fail@@ $puser"; fi
  fi

  systemctl disable --now "$unit" 2>/dev/null || true
  rm -f "/etc/systemd/system/$unit" /etc/macpanel-proxy/rules.nft /etc/macpanel-proxy/rules.nft.new
  if [ -d /etc/macpanel-proxy ]; then rmdir /etc/macpanel-proxy || true; fi
  systemctl daemon-reload
  nft delete table inet @@TABLE@@ 2>/dev/null || true
  echo "@@u_done@@"
}
main </dev/null
MACPANEL_UNDO
"""


def check_vps_user(u):
    if not isinstance(u, str) or not VPS_USER_RE.fullmatch(u):
        raise SourceError("nama akun proxy harus berawalan 'macpanel-' lalu huruf kecil atau angka")
    return u


def check_pubkey(k):
    if not isinstance(k, str) or not PUBKEY_RE.fullmatch(k):
        raise SourceError("kunci publik tidak valid")
    return k


def _fill(template, lang, values):
    text = TEXT[lang if lang in LANGS else "id"]
    # Satu kali jalan: nilai yang disisipkan tidak pernah dipindai lagi sebagai penanda.
    return re.sub(r"@@(\w+)@@", lambda m: values[m[1]] if m[1] in values else text[m[1]], template)


def setup_script(host, pubkey, user=DEFAULT_USER, lang="id"):
    q = shlex.quote
    return _fill(SETUP, lang, {"USER": q(check_vps_user(user)), "PUBKEY": q(check_pubkey(pubkey)), "HOST": q(check_host(host)), "MARK": q(MARK), "TABLE": TABLE})


def undo_script(user=DEFAULT_USER, lang="id"):
    return _fill(UNDO, lang, {"USER": shlex.quote(check_vps_user(user)), "MARK": shlex.quote(MARK), "TABLE": TABLE})


def parse_result(text):
    """Baris hasil dari VPS -> (user, [port sshd], sidik jari). Baris lain yang ikut tersalin diabaikan; terminal sempit bisa memotong baris, jadi
    dicoba juga dengan ganti baris dibuang. Lebih dari satu hasil berbeda = ditolak, bukan ditebak."""
    if not isinstance(text, str) or len(text) > 8000:
        text = ""
    hits = set(RESULT_RE.findall(" ".join(text.split()))) or set(RESULT_RE.findall(re.sub(r"[\r\n]+", "", text)))
    if len(hits) != 1:
        raise SourceError("baris hasil tidak dikenali; salin baris yang diawali MACPANEL-PROXY dari terminal VPS")
    user, ports, fp = hits.pop()
    nums = [] if ports == "-" else [int(p) for p in ports.split(",")]
    if any(not 1 <= p <= 65535 for p in nums):
        raise SourceError("baris hasil tidak dikenali; salin baris yang diawali MACPANEL-PROXY dari terminal VPS")
    return user, nums, fp
