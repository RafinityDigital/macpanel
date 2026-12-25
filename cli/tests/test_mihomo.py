"""mihomo connection tests without a real process: generated configuration, consent, secrets that do not leak, subscriptions, removal, system proxy guard."""

import io
import json
import os
import plistlib
import types

import pytest
from labcli import mihomo as M
from labcli import proxyacct as A
from labcli import proxysrc as P
from labcli import proxystat, subfetch, warp

UUID = "11111111-2222-4333-8444-555555555555"
PW = "Sandi-Rahasia-123"
URL = "https://sub.penyedia.example/api?token=TokenRahasia42"
TJ = f"trojan://{PW}@sg1.penyedia.example:443?sni=sg1.penyedia.example#SG"
VL = f"vless://{UUID}@sg2.penyedia.example:443?security=tls#VL"
SECRETS = (PW, UUID, "TokenRahasia42", "sub.penyedia", "sg1.penyedia", "sg2.penyedia", "trojan://", "vless://")


@pytest.fixture()
def env(monkeypatch):
    """Fake mihomo: `box` records the loaded configurations and the control calls."""
    box = types.SimpleNamespace(up=False, loaded=[], calls=[], bad=None, ports=None, delays={}, answers=None, fail_load=False, fetched=[], body="", usage={}, ips={}, nudged=[])

    def test(cfg):
        return box.bad(cfg) if box.bad else None

    def load(text):
        if box.fail_load:
            raise M.SourceError(M.REFUSED)
        box.up = True
        box.loaded.append(json.loads(text))

    def ctl(method, path, body=None, timeout=5):
        box.calls.append((method, path, body))
        return (204, None) if method in ("PUT", "DELETE") else (200, {})

    def snapshot():
        cfg = box.loaded[-1] if box.up and box.loaded else {"listeners": [], "proxies": [], "proxy-groups": []}
        px = {g["name"]: {"now": g["proxies"][0]} for g in cfg["proxy-groups"]}
        for p in cfg["proxies"]:
            ms = box.delays.get(p["name"].split("|")[1])
            px[p["name"]] = {"history": [] if ms is None else [{"time": "2026-12-22T10:00:00.123456+07:00", "delay": ms}]}
        return {"pid": 1 if box.up else None, "ports": {x["port"] for x in cfg["listeners"]} if box.ports is None else box.ports, "proxies": px}

    def sweep(sid, only_current=False):
        """box.answers: addresses of the servers that answer; None = not a single one."""
        return {p["name"].split("|")[1]: 50 for p in box.loaded[-1]["proxies"] if p["name"].startswith(sid + "|") and p["server"] in (box.answers or ())}

    def fetch(url, allow_http=False):
        box.fetched.append((url, allow_http))
        if isinstance(box.body, Exception):
            raise box.body
        return box.body, dict(box.usage)

    monkeypatch.setattr(M, "_test", test)
    monkeypatch.setattr(M, "_load", load)
    monkeypatch.setattr(M, "ctl", ctl)
    monkeypatch.setattr(M, "nudge", lambda sid, key: box.nudged.append((sid, key)))
    monkeypatch.setattr(M, "snapshot", snapshot)
    monkeypatch.setattr(M, "_age", lambda pid: 3600)
    monkeypatch.setattr(M, "listening", lambda pid: snapshot()["ports"])
    monkeypatch.setattr(M, "agent_stop", lambda: setattr(box, "up", False))
    monkeypatch.setattr(M, "agent_start", lambda: None)
    monkeypatch.setattr(M, "sweep", sweep)
    monkeypatch.setattr(M, "diagnose", lambda sid, port, run=None: "timeout")
    monkeypatch.setattr(M.os, "access", lambda *a: True)
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    monkeypatch.setattr(subfetch, "fetch", fetch)
    monkeypatch.setattr(A, "resolve", lambda hosts, *a: {h: box.ips.get(h, ["1.1.1.1"]) for h in hosts})
    monkeypatch.setattr(P, "warp_info", lambda *a, **k: {"proxy_port": 40000, "installed": False})
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [])
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: port in snapshot()["ports"])
    return box


def rec(sid="xx"):
    return P.load()["sources"][sid]


def keys(sid="xx"):
    return {s["name"]: s["key"] for s in M.servers(sid)["servers"]}


def cli(monkeypatch, capsys, *argv, stdin=""):
    from labcli.cli import build_parser

    monkeypatch.setattr("sys.stdin", types.SimpleNamespace(buffer=io.BytesIO(stdin.encode()), isatty=lambda: False))
    rc = P.egress_cmd(build_parser().parse_args(["egress", *argv]))
    out = capsys.readouterr()
    return rc, out.out + out.err


# ---- configuration


def test_config_is_ours_and_only_opens_loopback(env):
    M.add("satu", TJ)
    M.add("dua", VL)
    M.start("satu")
    M.start("dua")
    c = env.loaded[-1]
    assert set(c) == {
        "log-level",
        "mode",
        "allow-lan",
        "bind-address",
        "ipv6",
        "find-process-mode",
        "geo-auto-update",
        "unified-delay",
        "external-controller-unix",
        "profile",
        "dns",
        "listeners",
        "proxies",
        "proxy-groups",
        "rules",
    }
    assert c["allow-lan"] is False and c["log-level"] == "silent" and c["dns"]["enable"] and "listen" not in c["dns"] and c["rules"] == ["MATCH,REJECT"]
    assert "external-controller" not in c and "tun" not in c
    assert [(x["listen"], x["port"], x["proxy"]) for x in c["listeners"]] == [("127.0.0.1", rec("dua")["port"], "g-dua"), ("127.0.0.1", rec("satu")["port"], "g-satu")]
    assert {rec("satu")["port"], rec("dua")["port"]} <= set(range(40300, 40390)) and all(warp.panel_port(p) for p in (40300, 40389))
    names = {p["name"] for p in c["proxies"]} | {g["name"] for g in c["proxy-groups"]}
    assert all(set(g["proxies"]) <= names for g in c["proxy-groups"]) and "SG" not in names


def test_agent_never_gets_secrets_and_logs_nowhere():
    p = M.agent_plist()
    assert p["ProgramArguments"] == [M.BIN, "-d", str(M.base()), "-f", str(M.cfg_path())]
    assert p["KeepAlive"] is True and p["ThrottleInterval"] >= 10 and p["StandardOutPath"] == p["StandardErrorPath"] == "/dev/null"
    assert plistlib.loads(plistlib.dumps(p)) == p


def test_hostile_yaml_only_contributes_servers(env):
    y = f"""
external-controller: 0.0.0.0:9090
tun: {{enable: true}}
script: {{code: x}}
proxies:
  - {{name: "SG|../x", type: trojan, server: sg1.penyedia.example, port: 443, password: {PW}, dialer-proxy: evil, interface-name: en0, routing-mark: 5}}
  - {{name: lokal, type: trojan, server: localhost, port: 22, password: x}}
  - {{name: h, type: http, server: a.example, port: 1}}
proxy-providers: {{p: {{type: http, url: "http://127.0.0.1", path: /etc/x}}}}
"""
    env.ips = {"localhost": ["127.0.0.1"]}
    M.add("xx", y)
    M.start("xx")
    assert rec()["count"] == 1 and rec()["skipped"] == {"loopback": 1, "type": 1}
    text = json.dumps(env.loaded[-1])
    for word in ("evil", "en0", "9090", "tun", "script", "provider", "localhost", "/etc/x", "../x"):
        assert word not in text


# ---- consent for certificates and http


def test_skipping_certificates_needs_an_explicit_choice(env, err_code):
    link = f"trojan://{PW}@a.example:443?allowInsecure=1#A\n{TJ}"
    with pytest.raises(P.SourceError) as e:
        M.add("xx", link)
    assert err_code(str(e.value)) == ("err.px.asks_insecure", {"n": "1", "m": "2"}) and P.load()["sources"] == {}
    M.add("xx", link, tls="verify")
    M.start("xx")
    assert "skip-cert-verify" not in json.dumps(env.loaded[-1])
    assert {s["name"]: s["insecure"] for s in M.servers("xx")["servers"]} == {"A": "refused", "SG": ""}
    M.add("yy", link, tls="insecure")
    M.start("yy")
    got = {p["server"]: p.get("skip-cert-verify") for p in env.loaded[-1]["proxies"] if p["name"].startswith("yy|")}
    assert got == {"a.example": True, "sg1.penyedia.example": None}  # only the one that asks for it


def test_a_refresh_can_never_turn_checking_off(env):
    env.body = TJ
    M.add("xx", URL, tls="insecure")  # nothing asks for it yet, so no consent is stored
    assert rec()["tls"] == "verify"
    M.start("xx")
    env.body = TJ + "\ntrojan://pw@b.example:443?allowInsecure=1#B"
    out = M.refresh("xx")
    assert "PERINGATAN: 1 server meminta sertifikat TLS tidak diperiksa; permintaan itu tidak diikuti" in out
    assert "skip-cert-verify" not in json.dumps(env.loaded[-1])


def test_http_subscription_needs_consent(env, monkeypatch):
    seen = []
    monkeypatch.setattr(subfetch, "fetch", lambda url, allow: seen.append(allow) or (TJ, {}))
    M.add("xx", "http://sub.example/a", allow_http=True)
    assert seen == [True] and rec()["http"] is True


# ---- secrets


def test_nothing_secret_leaves_the_private_files(env, monkeypatch, capsys):
    env.body = f"{TJ}\n{VL}"
    shown = ""
    for argv, stdin in [
        (("add", "proxy", "--id", "akun"), f"{TJ}\n{VL}"), (("add", "proxy", "--id", "sub"), URL), (("start", "akun"), ""), (("start", "sub"), ""), (("servers", "akun"), ""),
        (("delay", "sub"), ""), (("refresh", "sub"), ""), (("pick", "akun", "SG"), ""), (("pick", "akun", PW), ""), (("status",), ""), (("test", "akun"), ""), (("use", "akun"), ""), (("stop", "sub"), ""),
        (("add", "proxy", "--id", "rusak"), f"trojan://{PW}@a.example:0"), (("add", "proxy", "--id", "rusak"), f"proxies:\n - password: '{PW}\n"),
    ]:  # fmt: skip
        shown += cli(monkeypatch, capsys, *argv, stdin=stdin)[1]
    env.body = subfetch.FetchError("status", 403)
    shown += cli(monkeypatch, capsys, "refresh", "sub")[1]
    shown += P.REG.read_text() + "".join(f.read_text() for f in proxystat.STATE.glob("*.json"))
    assert "OK: 2 server siap dipakai" in shown and "HTTP 403" in shown and "***.penyedia.example" in shown
    for s in SECRETS:
        assert s not in shown, s
    for f in [*P.DIR.rglob("*")]:
        assert f.stat().st_mode & 0o077 == 0, f
        if f.is_file() and PW in f.read_text():
            assert f in (M.secret_path("akun"), M.secret_path("sub"), M.cfg_path())


def test_failed_check_never_prints_mihomo_output(env, monkeypatch, tmp_path):
    monkeypatch.undo()
    monkeypatch.setattr(P, "DIR", tmp_path / "px")
    argv = []

    def run(a, timeout=30, input=None):
        argv.append(a)
        return types.SimpleNamespace(returncode=1, stdout=f"proxy 0: bad password {PW}", stderr="")

    monkeypatch.setattr(P, "_run", run)
    srv = {"key": "k", "name": "n", "insecure": False, "proxy": A.clean(A.parse_link(TJ))[0]}
    assert M.prune([srv]) == ([], 1)
    assert PW not in json.dumps(argv) and not (M.base() / "check.json").exists()
    monkeypatch.setattr(P, "_run", lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=PW, stderr=PW))
    with pytest.raises(P.SourceError) as e:
        M.prune([srv])
    assert str(e.value) == M.REFUSED


def test_removing_deletes_secrets_even_when_reload_fails(env):
    M.add("aa", TJ)
    M.add("bb", VL)
    M.start("aa")
    M.start("bb")
    assert PW in M.cfg_path().read_text()
    env.fail_load = True
    assert P.remove_source("aa") == "dihapus"
    assert not M.secret_path("aa").exists() and PW not in M.cfg_path().read_text() and set(P.load()["sources"]) == {"bb"}
    env.fail_load = False
    P.remove_source("bb")
    assert not M.cfg_path().exists() and not env.up and list(P.SECRETS.iterdir()) == []


def test_remove_is_refused_while_the_system_proxy_uses_it(env, monkeypatch):
    M.add("aa", TJ)
    M.start("aa")
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"enabled": True, "port": rec("aa")["port"]}])
    with pytest.raises(P.SourceError) as e:
        P.remove_source("aa")
    assert str(e.value) == P.CARRIES and M.secret_path("aa").exists()


# ---- running


def test_refused_config_changes_nothing(env):
    M.add("aa", TJ)
    M.start("aa")
    old = M.cfg_path().read_text()
    M.add("bb", VL)
    env.bad = lambda cfg: -1
    with pytest.raises(P.SourceError, match="tidak ada yang diubah"):
        M.start("bb")
    assert M.cfg_path().read_text() == old and rec("bb")["enabled"] is False


def test_failed_load_restores_the_old_file(env):
    M.add("aa", TJ)
    M.start("aa")
    old = M.cfg_path().read_text()
    M.add("bb", VL)
    env.fail_load = True
    with pytest.raises(P.SourceError):
        M.start("bb")
    assert M.cfg_path().read_text() == old and rec("bb")["enabled"] is False


def test_address_that_turned_local_is_left_out(env):
    env.body = f"{TJ}\n{VL}"
    M.add("xx", URL)
    env.ips = {"sg1.penyedia.example": ["192.168.1.9"]}
    M.start("xx")
    assert [p["server"] for p in env.loaded[-1]["proxies"]] == ["sg2.penyedia.example"]
    assert {s["name"]: s["blocked"] for s in M.servers("xx")["servers"]} == {"SG": True, "VL": False}
    env.ips["sg2.penyedia.example"] = ["127.0.0.1"]
    with pytest.raises(P.SourceError, match="tidak ada akun yang bisa dipakai"):
        M.start("xx")


def test_starting_without_mihomo_names_the_package(env, monkeypatch):
    M.add("xx", TJ)
    monkeypatch.setattr(P.os, "access", lambda *a: False)
    with pytest.raises(P.SourceError, match="brew install mihomo"):
        M.start("xx")
    assert P.status()["sources"][0]["installed"] is False


# ---- state


def test_state_and_reasons(env):
    M.add("xx", f"{TJ}\n{VL}")
    k = keys()
    assert M.state("xx", rec())["running"] is False
    M.start("xx")
    st = M.state("xx", rec())
    assert (st["up"], st["ms"], st["key"]) == (True, None, k["SG"])  # not tested yet does not mean failed
    env.delays = {k["SG"]: 120}
    d = P.status()["sources"][0]
    assert d["alive"] and d["server"] == {"name": "SG", "type": "trojan", "host": "***.penyedia.example", "ms": 120, "at": 1797908400} and d["why"] == ""
    env.delays = {k["SG"]: 0}
    assert M.explain("xx", rec()) == M.WHY_TEXT["all_down"]
    st = M.state("xx", rec())
    assert (st["up"], st["why"], st["why_first"]) == (False, "all_down", "timeout")
    env.ports = set()
    assert M.state("xx", rec())["why"] == "" and not M.serving("xx", rec())


def test_a_failed_first_test_right_after_boot_is_still_connecting(env, monkeypatch):
    """Regression 2026-12-24: after a Mac restart, the servers were tested 7 seconds before Tailscale was ready and showed as failed for almost a minute."""
    M.add("xx", TJ)
    M.start("xx")
    k = keys()["SG"]
    env.delays = {k: 0}
    age = [20]
    monkeypatch.setattr(M, "_age", lambda pid: age[0])
    monkeypatch.setattr(M.time, "time", lambda: 1797908400 + 6)
    M.proxystat.write("health", "xx", {"at": 1797900000, "why": "timeout"})  # a record from before the restart
    env.nudged.clear()
    d = P.status()["sources"][0]
    assert (d["running"], d["alive"], d["why"]) == (True, False, "") and env.nudged == [("xx", k)]
    age[0] = M.WARMUP_S + 1
    assert P.status()["sources"][0]["why"] == "timeout"  # one that is really down is still reported
    age[0] = 20
    M.explain("xx", rec())
    assert P.status()["sources"][0]["why"] != ""  # its reason was already looked up: not hidden


def test_an_old_failure_of_a_spare_server_is_tested_again(env, monkeypatch):
    """Regression 2026-12-24: a backup server failed its test right after the Mac started, and stayed marked as not answering although it was healthy."""
    M.add("xx", f"{TJ}\n{VL}")
    M.start("xx")
    k = keys()
    env.delays = {k["SG"]: 67, k["VL"]: 0}
    env.nudged.clear()
    monkeypatch.setattr(M.time, "time", lambda: 1797908400 + 10)
    assert [r["retest"] for r in M.servers("xx")["servers"]] == [False, False] and env.nudged == []
    monkeypatch.setattr(M.time, "time", lambda: 1797908400 + 60)
    assert {r["name"]: r["retest"] for r in M.servers("xx")["servers"]} == {"SG": False, "VL": True}
    assert env.nudged == [("xx", k["VL"])]


def test_process_age_is_read_from_ps(monkeypatch):
    out = [""]
    monkeypatch.setattr(M.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout=out[0]))
    for text, want in (("00:07\n", 7), ("   02:05", 125), ("01:00:01", 3601), ("2-01:00:00", 176400), ("", None), ("x", None)):
        out[0] = text
        assert M._age(1) == want


def test_an_old_failure_is_tested_again_instead_of_sticking(env, monkeypatch):
    """Regression 2026-12-23: the test right after a restart failed, and the healthy connection stayed marked as failed and was refused when chosen."""
    M.add("xx", TJ)
    M.start("xx")
    k = keys()["SG"]
    env.nudged.clear()
    env.delays = {k: 0}
    monkeypatch.setattr(M.time, "time", lambda: 1797908400 + 10)
    P.status()
    assert env.nudged == [] and not M.serving("xx", rec())  # tested just now: trusted
    monkeypatch.setattr(M.time, "time", lambda: 1797908400 + 60)
    P.status()
    assert env.nudged == [("xx", k)]
    assert not M.serving("xx", rec())  # tested again, still fails
    env.answers = ["sg1.penyedia.example"]
    assert M.serving("xx", rec())
    env.nudged.clear()
    env.delays = {k: 90}
    P.status()
    assert env.nudged == []


@pytest.mark.parametrize(
    "line,why",
    [
        ("[TCP] dial g-x 1 --> a:443 error: s.example:443 connect error: certificate fingerprints do not match", "tls_pin"),
        ("x error: s:1 connect error: tls: failed to verify certificate: x509: certificate signed by unknown authority", "tls"),
        ("x error: s:1 connect error: remote error: tls: handshake failure", "tls"),
        ("x error: authentication failed, status code: 404", "auth"),
        ("x error: REALITY authentication failed", "auth"),
        ("x error: s:1 connect error: dial tcp 1.2.3.4:1: connect: connection refused", "refused"),
        ("x error: s:1 connect error: dns resolve failed: couldn't find ip", "dns"),
        ("x error: dial tcp 1.2.3.4:1: i/o timeout", "timeout"),
        ("x error: s:1 connect error: context deadline exceeded", "timeout"),
        ("x error: dial tcp: connect: no route to host", "unreachable"),
        ("x error: s:1 connect error: EOF", "closed"),
        ("x error: aneh", "other"),
    ],
)
def test_classify(line, why):
    assert M.classify(line) == why


# ---- choosing a server


def test_pick_persists_and_touches_only_this_connection(env):
    M.add("xx", f"{TJ}\n{VL}")
    M.start("xx")
    n = len(env.loaded)
    k = keys()
    assert M.pick("xx", k["VL"]) == "VL" and rec()["pick"] == k["VL"]
    assert ("PUT", "/proxies/g-xx", {"name": f"xx|{k['VL']}"}) in env.calls and len(env.loaded) == n  # no full reload
    g = next(g for g in json.loads(M.cfg_path().read_text())["proxy-groups"] if g["name"] == "g-xx")
    assert g["proxies"][0] == f"xx|{k['VL']}"  # stays chosen after mihomo restarts
    assert M.pick("xx", "auto") == "auto" and rec()["pick"] == "auto"
    with pytest.raises(P.SourceError, match="muat ulang"):
        M.pick("xx", "tidak-ada")


def test_pick_after_an_upgrade_loads_the_new_configuration(env):
    """Regression 2026-12-24: the file was written without being loaded, then apply() thought nothing had changed and UDP never opened."""
    M.add("xx", f"{TJ}\n{VL}")
    M.start("xx")
    old = json.loads(M.cfg_path().read_text())
    old["listeners"][0]["udp"] = False
    P.write_private(M.cfg_path(), json.dumps(old))
    n = len(env.loaded)
    M.pick("xx", keys()["VL"])
    assert len(env.loaded) == n + 1 and json.loads(M.cfg_path().read_text())["listeners"][0]["udp"] is True


# ---- subscriptions


def test_refresh_keeps_choice_by_identity_then_name(env):
    env.body, env.usage = f"{TJ}\n{VL}", {"used": 5, "total": 10, "expire": 1900000000}
    M.add("xx", URL)
    assert rec()["usage"] == env.usage and rec()["mode"] == "sub" and env.fetched == [(URL, False)]
    M.pick("xx", "SG")
    old = rec()["pick"]
    env.body = f"{VL}\ntrojan://sandi-baru@sg1.penyedia.example:443#SG"
    M.refresh("xx")
    assert rec()["pick"] == old  # the password changed, the identity is the same
    env.body = "trojan://pw@pindah.example:443#SG"
    M.refresh("xx")
    assert rec()["pick"] == keys()["SG"] != old
    env.body = VL
    assert any("kembali ke otomatis" in x for x in M.refresh("xx")) and rec()["pick"] == "auto"


@pytest.mark.parametrize("body", ["", "<html>habis</html>", "proxies: []", "trojan://pw@10.0.0.1:443#p", subfetch.FetchError("timeout")])
def test_a_useless_refresh_keeps_the_old_list(env, body, monkeypatch):
    env.body = TJ
    M.add("xx", URL)
    before = (P.REG.read_text(), M.secret_path("xx").read_text())
    env.body = body
    env.ips = {"10.0.0.1": ["10.0.0.1"]}
    with pytest.raises(P.SourceError):
        M.refresh("xx")
    assert (P.REG.read_text(), M.secret_path("xx").read_text()) == before


def test_refresh_that_cannot_load_rolls_back(env):
    env.body = TJ
    M.add("xx", URL)
    M.start("xx")
    before = M.secret_path("xx").read_text()
    env.body, env.fail_load = VL, True
    with pytest.raises(P.SourceError):
        M.refresh("xx")
    assert M.secret_path("xx").read_text() == before and rec()["count"] == 1


def test_private_addresses_only_for_pasted_accounts(env):
    env.ips = {"sg1.penyedia.example": ["100.64.0.5"]}
    M.add("xx", TJ)
    env.body = TJ
    with pytest.raises(P.SourceError, match="jaringan pribadi"):
        M.add("yy", URL)


# ---- messages and commands


def test_every_refusal_has_a_translation(env, err_code):
    msgs = [f"koneksi belum tersambung: {w}" for w in M.WHY_TEXT.values()] + [f"tidak ada akun yang bisa dipakai: {w}" for w in A.SKIP_TEXT.values()]
    msgs += [*M.WHY_TEXT.values(), *A.SKIP_TEXT.values(), M.REFUSED, A.UNREADABLE_TEXT["yaml"].format(line=3), *(v for k, v in A.UNREADABLE_TEXT.items() if k != "yaml")]
    msgs += [subfetch.FetchError(c, 500).text() for c in subfetch.FETCH_TEXT]
    assert [m for m in msgs if not err_code(m)[0]] == []


def test_input_rules(env):
    for sid, body, why in [("tor", TJ, "dicadangkan"), ("X y", TJ, "huruf kecil"), ("xx", "", "tidak ada akun"), ("xx", "halo", "tidak dikenali"), ("xx", "ssr://a", "belum didukung")]:
        with pytest.raises(P.SourceError, match=why):
            M.add(sid, body)
    M.add(None, TJ)
    assert rec("sg")["label"] == "SG"
    with pytest.raises(P.SourceError, match="sudah ada"):
        M.add("sg", TJ)
    P.add_source("tor", "tor", {})
    for f in (M.servers, M.refresh, M.delay, lambda s: M.pick(s, "auto")):
        with pytest.raises(P.SourceError, match="tidak punya daftar server"):
            f("tor")


def test_oversized_paste_is_refused(env, monkeypatch, capsys):
    rc, out = cli(monkeypatch, capsys, "add", "proxy", stdin="a" * (M.MAX_PASTE + 1))
    assert rc == 1 and "terlalu besar" in out


def test_status_of_an_old_registry_is_unchanged(env, monkeypatch):
    monkeypatch.setattr(P, "loaded", lambda sid, run=None: False)
    P.DIR.mkdir(parents=True)
    P.REG.write_text(json.dumps({"active": "tor", "sources": {"tor": {"kind": "tor", "port": 40010}}}))
    d = P.status()
    assert d["active"] == "tor" and [s["id"] for s in d["sources"]] == ["tor"]


# ---- system proxy and guard


def test_guard_treats_dead_servers_like_a_dead_connection(env, monkeypatch, tmp_path):
    M.add("xx", TJ)
    M.start("xx")
    reg = P.load()
    reg["active"] = "xx"
    P.save(reg)
    monkeypatch.setattr(warp, "sysproxy_info", lambda run=None: {"enabled": True, "services": []})
    off = []
    monkeypatch.setattr(warp, "sysproxy_off", lambda *a, **k: off.append(1))
    st = tmp_path / "s.json"
    env.delays = {keys()["SG"]: 80}
    monkeypatch.setattr(M, "FRESH_S", 10**12)
    assert warp.guard_once(state_path=st, now=1000) == "ok"
    env.delays = {keys()["SG"]: 0}
    assert warp.guard_once(state_path=st, now=1015) == "waiting"
    assert warp.guard_once(state_path=st, now=1065) == "disabled" and off == [1]
    assert warp.egress_info()["proxy_alive"] is False


def test_use_refuses_a_connection_whose_servers_do_not_answer(env):
    M.add("xx", TJ)
    M.start("xx")
    assert P.use_source("xx") == "xx"
    env.delays = {keys()["SG"]: 0}
    with pytest.raises(P.SourceError, match="belum tersambung"):
        P.use_source("xx")


def test_moving_retests_a_connection_whose_last_success_is_old(env, monkeypatch, err_code):
    """mihomo does not test connections that are not in use. A server that died after its last test used to stay recorded as answering, so a move to it was
    answered with OK and all apps lost their internet."""
    M.add("aa", TJ)
    M.add("bb", VL)
    M.start("aa")
    M.start("bb")
    P.save({**P.load(), "active": "aa"})
    env.delays = {k: 80 for k in (*keys("aa").values(), *keys("bb").values())}  # success, 2 days ago
    moved = []
    monkeypatch.setattr(warp, "sysproxy_info", lambda run=None: {"enabled": True, "services": []})
    monkeypatch.setattr(warp, "sysproxy_on", lambda *a, **k: moved.append(P.active_id()))
    env.answers = ()
    with pytest.raises(P.SourceError) as e:
        P.switch_to("bb")
    assert err_code(str(e.value))[0] == "err.px.not_connected" and P.active_id() == "aa" and moved == []
    env.answers = {p["server"] for p in env.loaded[-1]["proxies"] if p["name"].startswith("bb|")}
    assert P.switch_to("bb") is True and P.active_id() == "bb" and moved == ["bb"]


def test_lock_is_released(env):
    with M.lock():
        with pytest.raises(P.SourceError, match="masih berjalan"):
            with M.lock(tries=2):
                pass
    with M.lock(tries=1):
        assert os.path.exists(P.DIR / "mihomo.lock")


# ---- names when adding


HASH = "21b8603d"


def names(sid="xx"):
    return [s["name"] for s in M.servers(sid)["servers"]]


def test_default_names_come_from_the_account_never_a_hash_or_the_word_proxy(env):
    M.add(None, f"trojan://{PW}@sg1.penyedia.example:443#{HASH}")
    (sid,) = P.load()["sources"]
    assert rec(sid)["label"] == "Trojan ***.penyedia.example" and sid == "trojan-penyedia" and names(sid) == ["Trojan ***.penyedia.example"]
    M.add(None, f"{TJ}\n{VL}")
    assert rec("sg-1")["label"] == "SG +1"
    M.add(None, TJ, name="Kantor Jakarta")
    M.add("lama", TJ)
    assert rec("kantor-jakarta")["label"] == "Kantor Jakarta" and "label" not in rec("lama")
    M.add("dari-panel", TJ, name="")
    assert rec("dari-panel")["label"] == "SG"


@pytest.mark.parametrize("title,want", [("Penyedia SG", "Penyedia SG"), ("", "***.penyedia.example"), ("TokenRahasia42", "***.penyedia.example"), ("https://x", "***.penyedia.example")])
def test_a_subscription_is_named_by_its_provider_without_leaking_the_url(env, title, want):
    env.body, env.usage = TJ, {"title": title} if title else {}
    M.add(None, URL)
    (s,) = P.load()["sources"].values()
    assert s["label"] == want and "title" not in s["usage"]


def test_titles_from_headers():
    f = subfetch.title_of
    assert f({"Profile-Title": "base64:U0cgQ2VwYXQ="}) == "SG Cepat" and f({"Profile-Title": "SG"}) == "SG" and f({"Profile-Title": "base64:!!"}) == ""
    assert f({"Content-Disposition": "attachment; filename*=UTF-8''Paket%20SG.yaml"}) == "Paket SG" and f({"Content-Disposition": 'attachment; filename="a.txt"'}) == "a" and f({}) == ""


@pytest.mark.parametrize(
    "name,shown", [(HASH, True), ("a1b2c3d4-0000-4000-8000-1234567890ab", True), (HASH + " (2)", True), ("SG 01", False), ("2026-12-31", False), ("facade", False), ("Singapore", False)]
)
def test_hash_like_server_names_are_replaced(name, shown):
    srv = {"key": "k", "name": name, "proxy": {"type": "vless", "server": "1.2.3.4"}}
    assert A.server_name(srv) == ("VLESS 1.2.*.*" if shown else name)
    assert A.server_name(srv, {"k": "Rumah"}) == "Rumah"


# ---- changing a connection


@pytest.fixture()
def running(env):
    """The connection `xx` (server SG) is running and chosen."""
    M.add("xx", TJ, name="Akun saya")
    M.start("xx")
    P.save({**P.load(), "active": "xx"})
    return env


NEW = "trojan://Sandi-Pengganti@baru.example:443#Baru"


def test_replacing_keeps_id_port_and_choice(running):
    port, n = rec()["port"], len(running.loaded)
    running.answers = {"baru.example"}
    out = M.replace("xx", NEW)
    assert out[0] == "OK: pengaturan koneksi diganti" and names() == ["Baru"]
    assert rec()["port"] == port and rec()["label"] == "Akun saya" and rec()["enabled"] and P.active_id() == "xx"
    for cfg in running.loaded[n:]:  # there is never a moment without the port that the system proxy uses
        assert port in {x["port"] for x in cfg["listeners"]}
    assert PW not in M.secret_path("xx").read_text() + M.cfg_path().read_text() and not M.secret_path(P.TRIAL).exists() and P.TRIAL not in M.cfg_path().read_text()


@pytest.mark.parametrize("answers", [None, {"sg1.penyedia.example"}])
def test_a_replacement_that_does_not_answer_is_rolled_back(running, answers, err_code):
    before = (P.REG.read_text(), M.secret_path("xx").read_text(), M.cfg_path().read_text())
    running.answers = answers
    with pytest.raises(P.SourceError) as e:
        M.replace("xx", NEW)
    code, args = err_code(str(e.value))
    assert code == "err.vps.edit_kept" and err_code(args["reason"])[0] == "err.px.why_timeout" and "Sandi" not in str(e.value)
    assert (P.REG.read_text(), M.secret_path("xx").read_text(), M.cfg_path().read_text()) == before
    assert json.loads(before[2]) == running.loaded[-1], "mihomo should load the old configuration again"
    assert not any("Sandi-Pengganti" in f.read_text() for f in P.DIR.rglob("*") if f.is_file())


def test_failure_while_swapping_puts_the_old_one_back(running, monkeypatch):
    before = (P.REG.read_text(), M.secret_path("xx").read_text(), M.cfg_path().read_text())
    running.answers = {"baru.example"}
    real = M._load

    def load(text):
        c = json.loads(text)
        if P.TRIAL not in text and any(p["server"] == "baru.example" for p in c["proxies"]):
            raise P.SourceError(M.REFUSED)
        real(text)

    monkeypatch.setattr(M, "_load", load)
    with pytest.raises(P.SourceError):
        M.replace("xx", NEW)
    assert (P.REG.read_text(), M.secret_path("xx").read_text(), M.cfg_path().read_text()) == before


def test_editing_a_stopped_connection_leaves_it_stopped(env):
    M.add("xx", TJ)
    env.answers = {"baru.example"}
    M.replace("xx", NEW)
    assert names() == ["Baru"] and rec()["enabled"] is False and not env.up


def test_replacing_with_unverified_certificates_still_asks(running, err_code):
    with pytest.raises(P.SourceError) as e:
        M.replace("xx", "trojan://p@baru.example:443?allowInsecure=1#B")
    assert err_code(str(e.value))[0] == "err.px.asks_insecure" and names() == ["SG"]


def test_adding_and_removing_servers(running, err_code):
    running.answers = {"sg1.penyedia.example", "sg2.penyedia.example"}
    assert M.server_add("xx", VL)[0] == "OK: 1 server ditambahkan" and names() == ["SG", "VL"] and rec()["count"] == 2
    for fn, code in [
        (lambda: M.server_add("xx", VL), "server_exists"),
        (lambda: M.server_add("xx", URL), "links_only"),
        (lambda: M.server_remove("xx", "tidak-ada"), "server_gone"),
    ]:
        with pytest.raises(P.SourceError) as e:
            fn()
        assert err_code(str(e.value))[0] == f"err.px.{code}"
    M.pick("xx", "SG")
    running.answers = set()
    with pytest.raises(P.SourceError, match="pengaturan lama tetap dipakai"):
        M.server_remove("xx", "SG")  # the one in use; the others do not answer
    assert names() == ["SG", "VL"]
    M.server_remove("xx", "VL")  # not in use: no test needed
    assert names() == ["SG"]
    with pytest.raises(P.SourceError) as e:
        M.server_remove("xx", "SG")
    assert err_code(str(e.value))[0] == "err.px.last_server"


def test_removing_the_picked_server_returns_to_automatic(running):
    running.answers = {"sg1.penyedia.example", "sg2.penyedia.example"}
    M.server_add("xx", VL)
    M.pick("xx", "SG")
    M.server_remove("xx", "SG")
    assert rec()["pick"] == "auto" and names() == ["VL"] and PW not in M.cfg_path().read_text()


@pytest.mark.parametrize("change", ["replace", "add", "remove", "refresh"])
def test_udp_is_measured_again_when_the_servers_behind_all_apps_change(running, monkeypatch, change):
    """Another server may not carry UDP. If it is not measured again, the panel still says video calls use the connection, but they are lost on the way."""
    from labcli import tun

    asked = []
    running.answers = {"sg1.penyedia.example", "sg2.penyedia.example", "baru.example"}
    if change == "refresh":
        running.body = TJ
        M.add("sub", URL)
        M.start("sub")
        P.save({**P.load(), "active": "sub"})
        running.body = NEW
    elif change == "remove":
        M.server_add("xx", VL)
        M.pick("xx", "SG")
    monkeypatch.setattr(tun, "sync", lambda run=None, udp=False: asked.append(udp))
    act = {"replace": lambda: M.replace("xx", NEW), "add": lambda: M.server_add("xx", VL), "remove": lambda: M.server_remove("xx", "SG"), "refresh": lambda: M.refresh("sub")}[change]
    act()
    assert asked == [True]


def test_a_change_is_kept_when_all_apps_cannot_be_asked_about_udp(running, monkeypatch):
    from labcli import tun

    running.answers = {"baru.example"}
    monkeypatch.setattr(tun, "sync", lambda run=None, udp=False: (_ for _ in ()).throw(tun.fail("no_answer")))
    out = M.replace("xx", NEW)
    assert out[0] == "OK: pengaturan koneksi diganti" and out[-1].startswith("PERINGATAN: ") and names() == ["Baru"]


def test_a_dead_new_server_is_not_added(running):
    running.answers = {"sg1.penyedia.example"}
    with pytest.raises(P.SourceError):
        M.server_add("xx", VL)
    assert names() == ["SG"]


def test_certificate_consent_is_per_question(env):
    a, b = "trojan://p1@a.example:443?allowInsecure=1#A", "trojan://p2@b.example:443?allowInsecure=1#B"
    env.answers = {"a.example", "b.example"}
    M.add("xx", a, tls="verify")
    M.start("xx")
    M.server_add("xx", b, tls="insecure")
    got = {p["server"]: p.get("skip-cert-verify") for p in env.loaded[-1]["proxies"]}
    assert got == {"a.example": None, "b.example": True}
    assert {s["name"]: s["insecure"] for s in M.servers("xx")["servers"]} == {"A": "refused", "B": "allowed"}


def test_server_names_survive_a_refresh_and_reject_secrets(env, err_code):
    env.body = f"{TJ}\n{VL}"
    M.add("xx", URL)
    M.server_rename("xx", "SG", "Singapura 1")
    M.refresh("xx")
    assert names() == ["Singapura 1", "VL"] and M.pick("xx", "Singapura 1") == "Singapura 1"
    for bad, code in [(PW, "err.vps.name_secret"), ("sg1.penyedia.example", "err.vps.name_secret"), ("vl", "err.px.server_name_taken"), ("a\nb", "err.vps.name_rule")]:
        with pytest.raises(P.SourceError) as e:
            M.server_rename("xx", "Singapura 1", bad)
        assert err_code(str(e.value))[0] == code
    for fn in (lambda: M.server_add("xx", TJ), lambda: M.server_remove("xx", "VL")):
        with pytest.raises(P.SourceError) as e:
            fn()
        assert err_code(str(e.value))[0] == "err.px.sub_locked"
    M.server_rename("xx", "Singapura 1", "")
    assert names() == ["SG", "VL"]


def test_edit_commands_print_no_secrets(running, monkeypatch, capsys):
    running.answers = {"baru.example", "sg2.penyedia.example"}
    shown = ""
    for argv, stdin in [
        (("edit", "xx", "--name=Akun rumah"), ""),
        (("edit", "xx", f"--name={PW}"), ""),
        (("edit", "xx", "--config-stdin", "--name=Akun baru"), NEW),
        (("server", "add", "xx"), VL),
        (("server", "add", "xx"), TJ),
        (("server", "rename", "xx", "--", "VL", "-Dua"), ""),
        (("server", "remove", "xx", "Baru"), ""),
        (("servers", "xx"), ""),
        (("status",), ""),
    ]:
        shown += cli(monkeypatch, capsys, *argv, stdin=stdin)[1]
    assert names() == ["-Dua"] and rec()["label"] == "Akun baru" and "nama tidak boleh memuat" in shown
    shown += P.REG.read_text()
    for s in (*SECRETS, "Sandi-Pengganti", "baru.example"):
        assert s not in shown, s


def test_an_interrupted_trial_leaves_no_secret_behind(env):
    M.save_doc(P.TRIAL, {"servers": []})
    M.add("xx", TJ)
    assert not M.secret_path(P.TRIAL).exists()


def test_server_names_are_looked_up_outside_the_connection():
    """While All apps is on, macOS DNS goes through this connection; without DNS of its own, a server named by domain cannot be reached again after a drop."""
    assert M._dns(["203.0.113.4", "2001:db8::1", "nas.local", "vps", "vps.ekor.ts.net"]) == {"enable": False}
    d = M._dns(["sg.penyedia.example", "vps.ekor.ts.net", "203.0.113.4", "2001:db8::1"])
    assert d["enable"] and d["nameserver"] == [*A.OWN_DNS, "system"] and d["nameserver-policy"] == {"vps.ekor.ts.net": ["system"]}
    assert "listen" not in d and "nameserver-policy" not in M._dns(["sg.penyedia.example"])
