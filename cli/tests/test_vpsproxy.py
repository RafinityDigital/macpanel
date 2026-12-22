"""Tes panduan VPS (kunci khusus, pencocokan sidik jari) dan keadaan tunnel. Tanpa VPS, tanpa launchd nyata, HOME selalu folder sementara."""

import json
import socket
import subprocess
import threading

import pytest
from labcli import cli, proxystat
from labcli import proxysrc as P
from labcli import vpsproxy as W
from labcli import vpsscript as V

FP = "SHA256:" + "A" * 43
FP2 = "SHA256:" + "B" * 43
LINE = f"MACPANEL-PROXY v1 user=macpanel-proxy port=22 hostkey={FP}"
T0 = 1_800_000_000.0


def done(argv, rc=0, out="", err=""):
    return subprocess.CompletedProcess(argv, rc, out, err)


class Mac:
    """launchctl, ps, ssh-keyscan, dan curl tiruan; ssh-keygen asli hanya untuk membuat dan memeriksa kunci sementara."""

    def __init__(self):
        self.calls, self.loaded, self.pid, self.age, self.scan_fp, self.silent, self.owner = [], False, 77, "05:00", FP, False, True

    def __call__(self, argv, timeout=30, input=None):
        self.calls.append(argv)
        prog = argv[0].rsplit("/", 1)[1]
        if prog == "launchctl":
            if argv[1] == "bootstrap":
                self.loaded = True
            elif argv[1] == "bootout":
                self.loaded = False
            return done(argv, 0 if self.loaded or argv[1] != "print" else 113, f"\tpid = {self.pid}\n" if self.loaded and self.pid else "")
        if prog == "ps":
            return done(argv, 0, self.age + "\n")
        if prog == "lsof":
            return done(argv, 0, f"{self.pid if self.owner else 1}\n")
        if prog == "ssh-keyscan":
            return done(argv, 0, "" if self.silent else "vps.example ssh-ed25519 AAAA\n")
        if prog == "ssh-keygen" and "-lf" in argv:
            return done(argv, 0, f"256 {self.scan_fp} x (ED25519)\n")
        if prog == "ssh-keygen":
            return subprocess.run(argv, input=input, text=True, capture_output=True)
        if prog == "curl":
            if P.TRACE_URL in argv:
                return done(argv, 0, "ip=203.0.113.99\nloc=SG\nwaktu=0.100000 0.142000\n")
            return done(argv, 0, "203.0.113.99" if "--socks5-hostname" in argv else "198.51.100.77")
        raise AssertionError(argv)


@pytest.fixture()
def mac(monkeypatch):
    m = Mac()
    m.up = True
    monkeypatch.setattr(P, "_run", m)
    monkeypatch.setattr(P, "warp_info", lambda *a, **k: {"proxy_port": 40000})
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: m.up and (port != 40100 or m.loaded))
    monkeypatch.setattr(proxystat, "internal_access", lambda port, ports, probe=None: {"loopback": "blocked", "metadata": "blocked"})
    P.LOGDIR.mkdir(parents=True)
    P.HOME.mkdir()
    return m


def finish(sid="vps-sg", line=LINE):
    lines, rest = W.finish(sid, line, sleep=lambda s: None)
    return lines + rest()


# ---- langkah 1: kunci khusus


def test_prepare_makes_a_dedicated_key_and_records_no_source(mac):
    W.prepare("vps-sg", "vps.example", 2222)
    k = P.HOME / ".ssh" / "macpanel_proxy_vps-sg"
    assert oct(k.stat().st_mode & 0o777) == "0o600" and V.PUBKEY_RE.fullmatch((k.parent / (k.name + ".pub")).read_text().strip())
    assert P.load()["sources"] == {} and P.load_pending() == {"vps-sg": {"host": "vps.example", "ssh_port": 2222, "user": "macpanel-proxy"}}
    assert not P.key_locked(str(k), subprocess_run), "tanpa passphrase"
    inode = k.stat().st_ino
    W.prepare("vps-sg", "vps2.example", 22)
    assert k.stat().st_ino == inode and P.load_pending()["vps-sg"]["host"] == "vps2.example", "mengulang hanya memperbaiki alamat, kunci tetap"


def subprocess_run(argv, timeout=30, input=None):
    return subprocess.run(argv, input=input, text=True, capture_output=True, timeout=timeout)


@pytest.mark.parametrize("name", ["macpanel_proxy_vps-sg", "macpanel_proxy_vps-sg.pub"])
@pytest.mark.parametrize("dangling", [False, True])
def test_prepare_never_overwrites_an_existing_file(mac, name, dangling):
    d = P.HOME / ".ssh"
    d.mkdir(parents=True)
    f = d / name
    f.symlink_to(d / "tidak-ada") if dangling else f.write_text("MILIK SAYA")
    with pytest.raises(P.SourceError, match="tidak akan ditimpa"):
        W.prepare("vps-sg", "vps.example")
    assert [x.name for x in d.iterdir()] == [name] and P.load_pending() == {}
    assert dangling or f.read_text() == "MILIK SAYA"


@pytest.mark.parametrize(
    "sid,host,port,user",
    [
        ("Bad", "h.example", 22, "macpanel-proxy"),
        ("../x", "h.example", 22, "macpanel-proxy"),
        ("tor", "h.example", 22, "macpanel-proxy"),
        ("v1", "h;id", 22, "macpanel-proxy"),
        ("v1", "h.example", 0, "macpanel-proxy"),
        ("v1", "h.example", 22, "root"),
    ],
)
def test_prepare_validates_before_touching_disk(mac, sid, host, port, user):
    with pytest.raises(P.SourceError):
        W.prepare(sid, host, port, user)
    assert not (P.HOME / ".ssh").exists() and mac.calls == []


def test_prepare_refuses_a_name_already_used(mac):
    P.save({"active": "vps", "sources": {"vps": {"kind": "ssh", "port": 40100}}})
    with pytest.raises(P.SourceError, match="sudah ada"):
        W.prepare("vps", "h.example")


def test_private_key_is_never_read_or_shown(mac, capsys):
    W.prepare("vps-sg", "vps.example")
    k = P.managed_key("vps-sg")
    secret = k.read_text().splitlines()[1]
    k.chmod(0o000)  # siapa pun yang membacanya akan gagal
    d = json.dumps(W.script("vps-sg"))
    k.chmod(0o600)
    assert secret not in d and "PRIVATE KEY" not in d
    assert finish() and secret not in P.REG.read_text() + json.dumps(P.status({"proxy_port": 40000}))


def test_script_contains_this_sources_public_key_and_language(mac):
    W.prepare("vps-sg", "vps.example")
    pub = (P.HOME / ".ssh" / "macpanel_proxy_vps-sg.pub").read_text().strip()
    d = W.script("vps-sg", "en")
    assert pub in d["setup"] and "Safe to run again" in d["setup"] and "userdel" in d["undo"]
    with pytest.raises(P.SourceError, match="tidak ada penyiapan"):
        W.script("lain")


# ---- langkah 3


def test_finish_pins_saves_starts_and_measures(mac):
    W.prepare("vps-sg", "vps.example", 22)
    out = finish()
    assert out == [
        "OK: sidik jari VPS cocok, sumber 'vps-sg' disimpan",
        "OK: tunnel ke VPS tersambung",
        "OK: IP keluar 203.0.*.*",
        "OK: akses internal VPS diblokir",
    ]
    rec = P.load()["sources"]["vps-sg"]
    assert rec["managed"] is True and rec["vps_ports"] == [22] and rec["key"].endswith("/.ssh/macpanel_proxy_vps-sg") and P.load_pending() == {}
    d = P.status({"proxy_port": 40000})["sources"][1]
    assert d["check"]["country"] == "SG" and d["check"]["ms"] == 42 and d["check"]["internal"] == {"loopback": "blocked", "metadata": "blocked"}
    assert "203.0.113.99" not in json.dumps(d) and W.script("vps-sg")["undo"]


def test_finish_with_other_host_key_saves_and_starts_nothing(mac):
    W.prepare("vps-sg", "vps.example")
    mac.scan_fp = FP2
    with pytest.raises(P.SourceError, match="TIDAK cocok"):
        finish()
    assert P.load()["sources"] == {} and "vps-sg" in P.load_pending() and not mac.loaded and P.managed_key("vps-sg").exists()


def test_finish_explains_a_wrong_ssh_port(mac):
    W.prepare("vps-sg", "vps.example", 22)
    mac.silent = True
    with pytest.raises(P.SourceError, match="tidak menjawab di port 22, sedangkan sshd di sana memakai port 2222"):
        finish(line=LINE.replace("port=22", "port=2222"))
    with pytest.raises(P.SilentHost):
        finish()


def test_finish_rejects_line_for_another_account_or_garbage(mac):
    W.prepare("vps-sg", "vps.example")
    for bad in (LINE.replace("macpanel-proxy", "macpanel-lain"), "x"):
        with pytest.raises(P.SourceError):
            finish(line=bad)
    assert not any(c[0] == P.KEYSCAN for c in mac.calls)


def test_finish_keeps_the_source_but_says_why_when_the_tunnel_fails(mac, monkeypatch):
    W.prepare("vps-sg", "vps.example")
    P.log_path("vps-sg").write_text("ssh: connect to host x port 22: Connection refused\n")  # percobaan lama: tidak boleh dilaporkan
    mac.up = False
    lines, rest = W.finish("vps-sg", LINE, sleep=lambda s: P.log_path("vps-sg").open("a").write("macpanel-proxy@vps.example: Permission denied (publickey).\r\n"))
    with pytest.raises(P.SourceError, match="tunnel belum tersambung: VPS menolak kunci"):
        rest()
    assert "vps-sg" in P.load()["sources"]


def test_cancel_and_remove_delete_only_the_key_the_panel_made(mac):
    ssh = P.HOME / ".ssh"
    W.prepare("vps-sg", "vps.example")
    (ssh / "id_lain").write_text("x")
    W.cancel("vps-sg")
    assert [f.name for f in ssh.iterdir()] == ["id_lain"] and P.load_pending() == {}
    W.prepare("vps-sg", "vps.example")
    finish()
    P.remove_source("vps-sg")
    assert [f.name for f in ssh.iterdir()] == ["id_lain"] and not list(proxystat.STATE.iterdir())
    with pytest.raises(P.SourceError):
        W.cancel("vps-sg")


@pytest.mark.parametrize("name", ["macpanel_vps_proxy", "macpanel_proxy_vps"])
def test_manual_source_like_the_existing_one_keeps_its_key_on_remove(mac, name):
    ssh = P.HOME / ".ssh"
    ssh.mkdir(parents=True)
    key = ssh / name
    key.write_text("k")
    key.chmod(0o600)
    P.add_source("vps", "ssh", {"host": "vps.example", "ssh_port": 22, "user": "ubuntu", "key": str(key), "fingerprint": FP})
    P.start_source("vps")
    d = P.status({"proxy_port": 40000})["sources"][1]
    assert d["alive"] and d["running"] and d["managed"] is False and d["user"] == "ubuntu" and d["check"] is None
    P.remove_source("vps")
    assert key.exists()


def test_every_step_works_from_the_command_line(mac, capsys, monkeypatch):
    monkeypatch.setattr(P.time, "sleep", lambda s: None)
    run = lambda *a: P.egress_cmd(cli.build_parser().parse_args(["egress", "vps", *a]))  # noqa: E731
    assert run("prepare", "vps-sg", "--host", "vps.example") == 0
    capsys.readouterr()
    assert run("script", "vps-sg") == 0
    plain = capsys.readouterr().out
    assert run("script", "vps-sg", "--json") == 0
    assert json.loads(capsys.readouterr().out)["setup"] == plain
    assert run("script", "vps-sg", "--undo") == 0 and "MACPANEL_UNDO" in capsys.readouterr().out
    assert run("finish", "vps-sg", LINE) == 0 and "tersambung" in capsys.readouterr().out
    assert run("cancel", "vps-sg") == 1 and "tidak ada penyiapan" in capsys.readouterr().err


# ---- alasan gagal dari stderr ssh (teks asli OpenSSH)


@pytest.mark.parametrize(
    "text,code",
    [
        ("ubuntu@h: Permission denied (publickey).", "key_rejected"),
        ("ssh: connect to host h port 22: Connection refused", "refused"),
        ("ssh: connect to host h port 22: Operation timed out", "timeout"),
        ("Connection timed out during banner exchange", "timeout"),
        ("ssh: connect to host h port 22: No route to host", "unreachable"),
        ("ssh: connect to host h port 22: Network is unreachable", "unreachable"),
        ("ssh: Could not resolve hostname h: nodename nor servname provided, or not known", "dns"),
        ("@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @\nHost key for h has changed and you have requested strict checking.\nHost key verification failed.", "host_key"),
        ("No ED25519 host key is known for h and you have requested strict checking.\nHost key verification failed.", "host_key"),
        ("bind [127.0.0.1]:40100: Address already in use\r\nchannel_setup_fwd_listener_tcpip: cannot listen to port: 40100\r\nCould not request local forwarding.", "port_busy"),
        ("Timeout, server h not responding.", "dropped"),
        ("client_loop: send disconnect: Broken pipe", "dropped"),
        ("Connection to h closed by remote host.", "dropped"),
        ("kex_exchange_identification: read: Connection reset by peer", "closed"),
        ("channel 5: open failed: connect failed: Connection refused\nchannel 6: open failed: administratively prohibited: open failed", ""),
        ("ssh: connect to host h port 22: Connection refused\nchannel 5: open failed: connect failed: Connection timed out", "refused"),
        ("ssh: connect to host h port 22: Connection refused\nu@h: Permission denied (publickey).", "key_rejected"),
        ("", ""),
    ],
)
def test_classify_real_openssh_messages(text, code):
    assert proxystat.classify(text) == code


def test_every_reason_has_a_text_known_to_the_panel(err_code):
    codes = {c for c, _ in proxystat._WHY} | {"key_locked", "key_missing", "other"}
    assert codes == set(proxystat.WHY_TEXT)
    for c, text in proxystat.WHY_TEXT.items():
        assert err_code(text)[0] == f"err.vps.why_{c}"
        assert err_code(f"tunnel belum tersambung: {text}") == ("err.vps.not_connected", {"reason": text})


def test_refusals_are_in_the_panel_catalog(mac, err_code):
    W.prepare("vps-sg", "vps.example")
    for fn in (
        lambda: W.prepare("Bad", "h"),
        lambda: W.prepare("v1", "h;"),
        lambda: W.finish("vps-sg", "x"),
        lambda: W.finish("lain", LINE),
        lambda: W.finish("vps-sg", LINE.replace("macpanel-proxy", "macpanel-x")),
        lambda: W.finish("vps-sg", LINE.replace("A" * 43, "C" * 43)),
    ):
        with pytest.raises(P.SourceError) as e:
            fn()
        assert err_code(str(e.value))[0], str(e.value)
    mac.silent = True
    for ln in (LINE, LINE.replace("port=22", "port=2222")):
        with pytest.raises(P.SourceError) as e:
            W.finish("vps-sg", ln)
        assert err_code(str(e.value))[0], str(e.value)


def test_passphrase_is_told_apart_from_a_rejected_key(mac):
    ssh = P.HOME / ".ssh"
    ssh.mkdir(parents=True)
    for name, pw in (("polos", ""), ("berpass", "rahasia-uji")):
        subprocess.run([P.KEYGEN, "-q", "-t", "ed25519", "-N", pw, "-f", str(ssh / name)], check=True)
    P.log_path("v1").write_text("u@h: Permission denied (publickey).\n")
    mac.loaded, mac.up = True, False
    why = lambda key: P.tunnel_state("v1", {"port": 40100, "key": str(ssh / key)})["why"]  # noqa: E731
    assert [why(k) for k in ("polos", "berpass", "hilang")] == ["key_rejected", "key_locked", "key_missing"]


def test_another_program_on_the_local_port_is_not_called_connected(mac):
    P.log_path("v1").write_text("Could not request local forwarding.\n")
    mac.loaded, mac.owner = True, False
    s = {"port": 40100, "key": "/k"}
    st = P.tunnel_state("v1", s)
    assert st["up"] is False and st["why"] == "port_busy"
    mac.owner = True
    assert P.tunnel_state("v1", s)["up"] is True, "galat lama di log tidak menang atas pemilik port yang sebenarnya"


# ---- tersambung sejak, terakhir putus


def walk(steps):
    c = {}
    for up, start, now in steps:
        c = proxystat.next_conn(c, up, start, now)
    return c


def test_conn_history_records_real_drops_only():
    c = walk([(True, T0, T0 + 5), (True, T0 + 1, T0 + 20)])
    assert c["since"] == T0 and "last_down" not in c, "pembulatan umur proses bukan putus"
    c = proxystat.next_conn(c, False, None, T0 + 35)
    assert c["last_down"] == T0 + 35 and c["approx"] is False and "since" not in c
    assert proxystat.next_conn(c, False, None, T0 + 50)["last_down"] == T0 + 35, "masih putus, bukan putus baru"
    c = proxystat.next_conn(c, True, T0 + 60, T0 + 62)
    assert c["since"] == T0 + 60 and c["last_down"] == T0 + 35


def test_conn_drop_between_observations_is_noticed_from_the_new_process():
    c = walk([(True, T0, T0 + 10), (True, T0 + 30, T0 + 40)])
    assert (c["last_down"], c["approx"], c["since"]) == (T0 + 30, False, T0 + 30)
    c = walk([(True, T0, T0 + 10), (True, T0 + 9000, T0 + 9100)])
    assert c["approx"] is True, "tidak ada yang mengamati: hanya batas akhirnya yang diketahui"


def test_stop_and_start_on_purpose_are_not_a_drop(mac):
    W.prepare("vps-sg", "vps.example")
    finish()
    P.stop_source("vps-sg")
    s = P.load()["sources"]["vps-sg"]
    st = P.tunnel_state("vps-sg", s)
    assert st == {"running": False, "up": False, "why": "", "since": None, "last_down": None, "approx": False}
    P.start_source("vps-sg")
    assert P.tunnel_state("vps-sg", s)["last_down"] is None
    mac.up = False
    assert P.tunnel_state("vps-sg", s)["last_down"] is not None


def test_state_files_are_private_and_failure_to_write_is_harmless(mac, monkeypatch):
    proxystat.observe("v1", True, T0, T0)
    assert oct((proxystat.STATE / "conn-v1.json").stat().st_mode & 0o777) == "0o600"
    monkeypatch.setattr(proxystat.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("penuh")))
    assert proxystat.observe("v1", False, None, T0 + 5)["up"] is False


def test_guard_hook_swallows_every_error(monkeypatch):
    from labcli import warp

    monkeypatch.setattr(P, "watch_tunnels", lambda: 1 / 0)
    warp._watch_tunnels()


@pytest.mark.parametrize("s,want", [("05:07", 307), ("01:00:00", 3600), ("2-03:04:05", 183845), ("", None), ("x", None)])
def test_parse_etime(s, want):
    assert proxystat.parse_etime(s) == want


# ---- uji akses internal: SOCKS5 tiruan yang, seperti ssh -D, selalu membalas "berhasil"


def socks(behaviour):
    srv = socket.create_server(("127.0.0.1", 0))

    def serve():
        c, _ = srv.accept()
        with c:
            c.recv(3)
            c.sendall(b"\x05\x00")
            serve.req = c.recv(10)
            c.sendall(b"\x05\x00\x00\x01" + b"\0" * 6)
            if behaviour == "open":
                c.sendall(b"SSH-2.0-x\r\n")
            elif behaviour == "silent":
                stop.wait(3)

    stop = threading.Event()
    threading.Thread(target=serve, daemon=True).start()
    return srv.getsockname()[1], serve, stop


@pytest.mark.parametrize("behaviour,want", [("open", True), ("closed", False), ("silent", None)])
def test_reachable_counts_only_real_data(behaviour, want):
    port, serve, stop = socks(behaviour)
    assert proxystat.reachable(port, "169.254.169.254", 80, timeout=0.5) is want
    stop.set()
    assert serve.req == b"\x05\x01\x00\x01\xa9\xfe\xa9\xfe\x00\x50"


def test_reachable_is_unknown_when_the_proxy_itself_is_down():
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    assert proxystat.reachable(port, "127.0.0.1", 22, timeout=0.5) is None


def test_internal_access_also_tries_the_real_sshd_port():
    hit = []

    def probe(port, ip, p, payload=b"", timeout=6):
        hit.append((ip, p))
        return p == 2222

    assert proxystat.internal_access(1, [2222, 22], probe) == {"loopback": "open", "metadata": "blocked"}
    assert hit == [("127.0.0.1", 22), ("127.0.0.1", 2222), ("169.254.169.254", 80)]
    assert proxystat.internal_access(1, [], lambda *a: None) == {"loopback": "unknown", "metadata": "unknown"}
