"""Tes perintah tempel untuk VPS: bentuk, pengutipan, dan perilakunya bila dijalankan di folder sementara dengan alat tiruan.

Yang TIDAK dibuktikan di sini: nft, useradd, systemd, dan sshd Linux yang asli. Tiruan hanya membuktikan alur, urutan, dan isi berkas.
"""

import os
import re
import shutil
import subprocess

import pytest
from labcli import vpsscript as V
from labcli.proxysrc import SourceError

PUB = "ssh-ed25519 " + "A" * 68 + " macpanel-proxy-vps-sg"
FP = "SHA256:" + "A" * 43
EVIL = ["x;id", "$(id)", "`id`", "a b", "a'b", 'a"b', "a\nid", "a|b", "a&b", "a>b", "-oProxyCommand=x", "a\\b", "@@HOST@@", "é", "", None, "x" * 300]
ALL = [f(lang=lang) for lang in V.LANGS for f in (lambda lang: V.setup_script("vps.example.com", PUB, lang=lang), lambda lang: V.undo_script(lang=lang))]


@pytest.mark.parametrize("bad", EVIL)
def test_every_interpolated_value_rejects_injection(bad):
    with pytest.raises(SourceError):
        V.setup_script(bad, PUB)
    with pytest.raises(SourceError):
        V.setup_script("vps.example.com", bad)
    with pytest.raises(SourceError):
        V.setup_script("vps.example.com", PUB + " " + str(bad))
    for f in (lambda: V.setup_script("vps.example.com", PUB, bad), lambda: V.undo_script(bad)):
        with pytest.raises(SourceError):
            f()


@pytest.mark.parametrize("user", ["root", "ubuntu", "macpanel", "macpanel-", "Macpanel-proxy", "macpanel-a-b"])
def test_existing_accounts_can_never_be_selected(user):
    with pytest.raises(SourceError):
        V.undo_script(user)


@pytest.mark.parametrize("script", ALL)
def test_paste_is_safe_text_and_valid_shell(script):
    assert script.isascii() and "\t" not in script and "!" not in script, "tab memicu pelengkapan, tanda seru memicu ekspansi riwayat"
    assert "@@" not in script and max(map(len, script.splitlines())) < 1000
    assert not re.search(r"\b(curl|wget|apt|apt-get|dnf|yum|pip|git)\b", script), "tidak boleh mengunduh"
    assert not re.search(r"iptables|ufw|flush ruleset|>+ *\S*sshd_config", script)
    first, *body, last = script.rstrip("\n").splitlines()
    word = re.fullmatch(r"\$\(command -v sudo\) bash <<'(\w+)'", first)[1]
    assert last == word and body[-1] == "main </dev/null" and word not in "\n".join(body)
    for text in (script, "\n".join(body)):
        r = subprocess.run(["/bin/bash", "-n"], input=text, text=True, capture_output=True)
        assert r.returncode == 0 and not r.stderr, r.stderr


def test_texts_are_complete_and_cannot_break_quoting():
    assert V.TEXT["id"].keys() == V.TEXT["en"].keys()
    for d in V.TEXT.values():
        for k, v in d.items():
            assert not re.search(r'["$`\\!@]', v), k


def test_truncated_paste_runs_nothing():
    body = V.setup_script("vps.example.com", PUB).splitlines()[1:-1]
    cut = "\n".join(body[: len(body) // 2]).replace("main() {", "main() {\n echo JALAN")
    assert "JALAN" not in subprocess.run(["/bin/bash"], input=cut, text=True, capture_output=True).stdout


# ---- dijalankan sungguhan oleh bash, dengan sistem tiruan di folder sementara

STUBS = {
    "id": """case "$*" in -u) echo 0;; "-u "*) echo 998;; "-gn "*) echo "$2";; "-Gn "*) echo "$2$(cat $T/extra-groups 2>/dev/null)";; esac""",
    "getent": """case "$1" in passwd) grep "^$2:" $T/passwd;; ahosts) printf '203.0.113.9 STREAM %s\\n203.0.113.9 DGRAM\\n2001:db8::9 STREAM\\n' "$2";; esac""",
    "useradd": """echo "useradd $*" >> $T/log; for u in "$@"; do :; done; mkdir -p "$T/home/$u"; echo "$u:x:998:998:MacPanel-proxy:$T/home/$u:/nologin" >> $T/passwd""",
    "usermod": """echo "usermod $*" >> $T/log""",
    "userdel": """echo "userdel $*" >> $T/log; [ -e $T/userdel-fails ] && exit 8; grep -v "^$2:" $T/passwd > $T/p2; mv $T/p2 $T/passwd""",
    "pkill": """echo "pkill $*" >> $T/log; ls $T/home/*/.ssh/authorized_keys >> $T/log 2>/dev/null; exit 1""",
    "chown": """echo "chown $*" >> $T/log""",
    "restorecon": "exit 0",
    "sleep": "exit 0",
    "install": """a=(); while [ $# -gt 0 ]; do case "$1" in -o|-g) shift;; *) a+=("$1");; esac; shift; done; /usr/bin/install "${a[@]}" """,
    "sshd": """[ -e $T/sshd-broken ] && exit 1; cat $T/sshd-T""",
    "systemctl": """echo "systemctl $*" >> $T/log; [ "$1" = restart ] && [ -e $T/unit-fails ] && exit 1; exit 0""",
    "nft": """echo "nft $*" >> $T/log; [ "$*" = "-c -f -" ] && { cat > $T/checked; [ -e $T/nft-refuses ] && exit 1; }; exit 0""",
    "nologin": "exit 1",
}


@pytest.fixture(scope="module")
def stubs(tmp_path_factory):
    """Satu salinan untuk semua tes: macOS memeriksa setiap berkas program baru saat pertama dijalankan, dan itu lambat."""
    d = tmp_path_factory.mktemp("stubs")
    for name, body in STUBS.items():
        (d / name).write_text(f"#!/bin/bash\n{body}\n")
        (d / name).chmod(0o755)
    return d


@pytest.fixture()
def vps(tmp_path, stubs):
    t, stub = tmp_path, tmp_path / "bin"
    stub.mkdir()
    for d in ("etc/ssh", "etc/systemd/system", "run", "home"):
        (t / d).mkdir(parents=True)
    for name in STUBS:
        (stub / name).symlink_to(stubs / name)
    (t / "passwd").write_text("root:x:0:0:root:/root:/bin/bash\n")
    (t / "etc/resolv.conf").write_text("nameserver 127.0.0.53\nnameserver 169.254.169.254\nnameserver fe80::1%eth0\nnameserver 2001:db8::53\nsearch x\n")
    subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(t / "etc/ssh/ssh_host_ed25519_key")], check=True)
    (t / "sshd-T").write_text(
        f"port 2222\nport 22\nhostkey {t}/etc/ssh/ssh_host_ed25519_key\nallowtcpforwarding yes\ndisableforwarding no\npubkeyauthentication yes\nauthorizedkeysfile .ssh/authorized_keys .ssh/authorized_keys2\n"
    )

    def run(script):
        body = "\n".join(script.splitlines()[1:-1])  # tanpa baris sudo: tes tidak pernah memanggil sudo
        body = body.replace("PATH=/usr/sbin:/usr/bin:/sbin:/bin", f"PATH={stub}:/usr/bin:/bin")
        body = body.replace("nologin=/usr/sbin/nologin", f"nologin={stub}/nologin").replace("nologin=/sbin/nologin", "nologin=/tidak-ada")
        for d in ("/etc/", "/run/", "/home/"):
            body = re.sub(rf"(?<![\w}}/]){d}", f"{t}{d}", body)
        assert "sudo " not in body.replace("tanpa sudo", "").replace("dengan sudo", "")
        r = subprocess.run(["/bin/bash"], input=body, text=True, capture_output=True, env={"PATH": f"{stub}:/usr/bin:/bin", "T": str(t)}, cwd=t)
        return r

    (t / "run/systemd/system").mkdir(parents=True)
    run.t, run.stub = t, stub
    run.log = lambda: (t / "log").read_text() if (t / "log").exists() else ""
    run.keys = t / "home/macpanel-proxy/.ssh/authorized_keys"
    run.fp = subprocess.run(["/usr/bin/ssh-keygen", "-lf", str(t / "etc/ssh/ssh_host_ed25519_key.pub")], capture_output=True, text=True).stdout.split()[1]
    return run


def setup(lang="id"):
    return V.setup_script("vps.example.com", PUB, lang=lang)


@pytest.mark.parametrize("lang", V.LANGS)
def test_setup_end_to_end_and_result_line_is_understood_by_the_panel(vps, lang):
    r = vps(setup(lang))
    assert r.returncode == 0, r.stderr
    assert V.parse_result(r.stdout) == ("macpanel-proxy", [2222, 22], vps.fp)
    assert r.stdout.rstrip().splitlines()[-1].startswith("MACPANEL-PROXY v1 "), "baris hasil harus terakhir"
    assert vps.keys.read_text() == 'restrict,port-forwarding,permitlisten="127.0.0.1:1",command="/bin/false" ' + PUB + "\n"
    assert oct(vps.keys.stat().st_mode & 0o777) == "0o600" and oct(vps.keys.parent.stat().st_mode & 0o777) == "0o700"
    assert "useradd --system --user-group --create-home" in vps.log() and "usermod --shell" in vps.log() and "--password *" in vps.log()
    unit = (vps.t / "etc/systemd/system/macpanel-proxy-firewall.service").read_text()
    assert "After=nftables.service" in unit and "PartOf=nftables.service" in unit and "ExecStart=" in unit and "ExecStop" not in unit


def test_rules_cover_the_spec_and_only_the_proxy_uid(vps):
    vps(setup())
    rules = (vps.t / "etc/macpanel-proxy/rules.nft").read_text()
    code = [ln.strip() for ln in rules.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    assert code[:3] == ["add table inet macpanel_proxy", "delete table inet macpanel_proxy", "table inet macpanel_proxy {"]
    assert "type filter hook output priority 0; policy accept;" in code and code.count("meta skuid 998 jump proxy_user") == 1
    chain = code[code.index("chain proxy_user {") + 1 :]
    assert chain[0] == "ct state established,related accept"
    accepts = [c for c in chain if c.endswith("accept")][1:]
    assert accepts == [
        "ip daddr 127.0.0.53 udp dport 53 accept", "ip daddr 127.0.0.53 tcp dport 53 accept",
        "ip daddr 169.254.169.254 udp dport 53 accept", "ip daddr 169.254.169.254 tcp dport 53 accept",
        "ip6 daddr 2001:db8::53 udp dport 53 accept", "ip6 daddr 2001:db8::53 tcp dport 53 accept",
    ]  # fmt: skip
    deny = "reject with icmpx type admin-prohibited"
    rest = chain[1 + len(accepts) :]
    assert rest[:3] == [f"fib daddr type local {deny}", f"ip6 daddr 2001:db8::9 {deny}", f"ip daddr 203.0.113.9 {deny}"] or rest[:3] == [
        f"fib daddr type local {deny}", f"ip daddr 203.0.113.9 {deny}", f"ip6 daddr 2001:db8::9 {deny}",
    ]  # fmt: skip
    for net in ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/4", "::1", "fc00::/7", "fe80::/10", "ff00::/8"):
        assert re.search(rf"[{{ ]{re.escape(net)}[, ]", rules), net


def test_running_twice_changes_nothing_and_keeps_other_keys(vps):
    vps(setup())
    vps.keys.write_text(vps.keys.read_text() + "ssh-ed25519 LAIN tanpa-newline")
    vps(V.setup_script("vps.example.com", PUB.replace("AAAA", "BBBB")))
    vps(setup())
    lines = vps.keys.read_text().splitlines()
    assert len(lines) == 3 and lines[1] == "ssh-ed25519 LAIN tanpa-newline" and vps.log().count("useradd ") == 1


def test_same_key_with_weaker_options_is_not_silently_accepted(vps):
    vps(setup())
    vps.keys.write_text(PUB + "\n")
    r = vps(setup())
    assert r.returncode == 1 and "opsi lain" in r.stderr and "MACPANEL-PROXY" not in r.stdout and vps.keys.read_text() == PUB + "\n"


@pytest.mark.parametrize("breakage", ["nft", "nft-refuses", "systemd", "hostkey"])
def test_missing_prerequisite_stops_before_any_change(vps, breakage):
    if breakage == "nft":
        (vps.stub / "nft").unlink()
    elif breakage == "nft-refuses":
        (vps.t / "nft-refuses").touch()
    elif breakage == "systemd":
        shutil.rmtree(vps.t / "run/systemd")
    else:
        (vps.t / "etc/ssh/ssh_host_ed25519_key.pub").unlink()
    r = vps(setup())
    assert r.returncode == 1 and r.stderr.startswith("MacPanel: ") and "MACPANEL-PROXY" not in r.stdout
    assert "useradd" not in vps.log() and "systemctl" not in vps.log() and not (vps.t / "etc/macpanel-proxy").exists()


def test_key_is_never_installed_when_the_limits_fail_to_load(vps):
    (vps.t / "unit-fails").touch()
    r = vps(setup())
    assert r.returncode == 1 and "Kunci Mac tidak dipasang" in r.stderr and not vps.keys.exists()


@pytest.mark.parametrize("make", [setup, V.undo_script])
def test_account_not_made_by_macpanel_is_left_alone(vps, make):
    (vps.t / "passwd").write_text("macpanel-proxy:x:1000:1000:Orang Lain:/home/x:/bin/bash\n")
    r = vps(make())
    assert r.returncode == 1 and "bukan buatan MacPanel" in r.stderr
    assert not re.search("usermod|userdel|pkill|systemctl", vps.log())


def test_account_with_extra_groups_is_refused(vps):
    vps(setup())
    (vps.t / "extra-groups").write_text(" sudo")
    r = vps(setup())
    assert r.returncode == 1 and "grup lain" in r.stderr


def test_symlinked_ssh_folder_is_refused(vps):
    vps(setup())
    shutil.rmtree(vps.keys.parent)
    (vps.t / "target").mkdir()
    vps.keys.parent.symlink_to(vps.t / "target")
    r = vps(setup())
    assert r.returncode == 1 and "symlink" in r.stderr and not os.listdir(vps.t / "target")


@pytest.mark.parametrize(
    "conf,word",
    [
        ("allowusers ubuntu\nallowusers root@10.0.0.1\n", "AllowUsers"),
        ("allowgroups sudo\n", "AllowGroups"),
        ("denyusers macpanel-*\n", "DenyUsers"),
        ("denygroups macpanel-proxy\n", "DenyGroups"),
        ("allowusers ubuntu\nallowusers macpanel-proxy@*\n", ""),
        ("allowusers mac*\nallowgroups macpanel-proxy\n", ""),
    ],
)
def test_sshd_restrictions_are_reported_but_not_changed(vps, conf, word):
    before = (vps.t / "sshd-T").read_text()
    (vps.t / "sshd-T").write_text(before + conf)
    r = vps(setup())
    assert r.returncode == 0 and V.parse_result(r.stdout)[0] == "macpanel-proxy"
    assert (word in r.stdout and "PERHATIAN" in r.stdout) if word else "PERHATIAN" not in r.stdout


@pytest.mark.parametrize(
    "old,new,word",
    [
        ("allowtcpforwarding yes", "allowtcpforwarding no", "AllowTcpForwarding"),
        ("allowtcpforwarding yes", "allowtcpforwarding remote", "AllowTcpForwarding"),
        ("allowtcpforwarding yes", "allowtcpforwarding local", ""),
        ("disableforwarding no", "disableforwarding yes", "DisableForwarding"),
        ("pubkeyauthentication yes", "pubkeyauthentication no", "PubkeyAuthentication"),
        ("authorizedkeysfile .ssh/authorized_keys", "authorizedkeysfile /etc/keys/%u", "AuthorizedKeysFile"),
    ],
)
def test_sshd_settings_that_break_the_tunnel_are_reported(vps, old, new, word):
    f = vps.t / "sshd-T"
    f.write_text(f.read_text().replace(old, new).replace(" .ssh/authorized_keys2", ""))
    r = vps(setup())
    assert r.returncode == 0 and ((word in r.stdout) if word else "PERHATIAN" not in r.stdout)


def test_unreadable_sshd_config_still_finishes_with_a_warning(vps):
    (vps.t / "sshd-broken").touch()
    r = vps(setup())
    assert r.returncode == 0, r.stderr
    assert V.parse_result(r.stdout) == ("macpanel-proxy", [], vps.fp) and "pengaturan sshd tidak terbaca" in r.stdout


def test_undo_revokes_the_key_first_and_removes_everything(vps):
    vps(setup())
    r = vps(V.undo_script())
    assert r.returncode == 0, r.stderr
    log = vps.log()
    assert "authorized_keys" not in log.split("pkill", 1)[1], "kunci harus sudah hilang saat sambungan diputus"
    assert log.index("userdel") < log.index("nft delete table inet macpanel_proxy")
    assert "macpanel-proxy" not in (vps.t / "passwd").read_text() and not (vps.t / "etc/macpanel-proxy").exists()
    assert not (vps.t / "etc/systemd/system/macpanel-proxy-firewall.service").exists()
    assert vps(V.undo_script()).returncode == 0, "aman dijalankan ulang"


def test_undo_keeps_the_limits_when_the_account_cannot_be_removed(vps):
    vps(setup())
    (vps.t / "userdel-fails").touch()
    r = vps(V.undo_script())
    assert r.returncode == 1 and "nft delete" not in vps.log() and (vps.t / "etc/macpanel-proxy/rules.nft").exists()


# ---- baris hasil


def line(user="macpanel-proxy", port="22", fp=FP):
    return f"MACPANEL-PROXY v1 user={user} port={port} hostkey={fp}"


def test_parse_result_tolerates_surrounding_text_and_wrapping():
    want = ("macpanel-proxy", [22], FP)
    assert V.parse_result(line()) == V.parse_result("Selesai.\n\n  " + line() + "\nroot@vps:~# ") == want
    assert V.parse_result(line()[:70] + "\r\n" + line()[70:]) == want, "baris terpotong oleh lebar terminal"
    assert V.parse_result(line() + "\n" + line()) == want


@pytest.mark.parametrize(
    "bad",
    [
        "",
        None,
        "halo",
        line(user="root"),
        line(user="macpanel-x;id"),
        line(port="0"),
        line(port="70000"),
        line(port="22;id"),
        line(fp="SHA256:short"),
        line(fp=FP + "A"),
        line() + "\n" + line(port="23"),
        "x" * 9000 + line(),
    ],
)
def test_parse_result_rejects(bad):
    with pytest.raises(SourceError, match="tidak dikenali"):
        V.parse_result(bad)
