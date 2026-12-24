"""Tes `lab doh`: paket DNS, stamp, urutan pasang dengan pengurungan, kembali persis seperti semula, penjaga, deteksi pencegatan.
Dunia tiruan: tidak menyentuh jaringan, networksetup, launchctl, atau dnsmasq nyata."""

import base64
import struct
import subprocess

import pytest
from labcli import launchd
from labcli import securedns as D

LAB_IP = "100.64.0.9"


class World:
    """Keadaan tiruan: DNS tiap layanan, siapa yang menjawab di (host, port), dan catatan perintah."""

    def __init__(self):
        self.dns = {"Wi-Fi": ["1.1.1.1", "1.0.0.1"], "Ethernet": [], "Thunderbolt Bridge": []}
        self.up = set()
        self.lab_ok = True
        self.fail_set = None
        self.brew_rc = 0
        self.calls = []
        self.launch = []
        self.sudo_calls = []
        self.agents = set()

    def run(self, argv, timeout=30):
        self.calls.append(argv)
        exe, a = argv[0], argv[1:]
        ok = lambda out="": subprocess.CompletedProcess(argv, 0, out, "")  # noqa: E731
        if exe.endswith("networksetup"):
            if a[0] == "-listallnetworkservices":
                return ok("An asterisk (*) denotes that a network service is disabled.\n" + "\n".join(self.dns) + "\n*Dimatikan\n")
            if a[0] == "-getdnsservers":
                v = self.dns[a[1]]
                return ok("\n".join(v) + "\n" if v else f"There aren't any DNS Servers set on {a[1]}.\n")
            if a[0] == "-setdnsservers":
                if a[1] == self.fail_set:
                    return subprocess.CompletedProcess(argv, 1, "", "ditolak")
                self.dns[a[1]] = [] if a[2:] == ["Empty"] else list(a[2:])
                return ok()
        if exe.endswith("scutil"):
            return ok(getattr(self, "scutil", "resolver #1\n  nameserver[0] : 127.0.0.1\n"))
        if exe.endswith("brew") and a[:2] == ["install", "dnscrypt-proxy"]:
            return subprocess.CompletedProcess(argv, self.brew_rc, "", "gagal" if self.brew_rc else "")
        raise AssertionError(f"perintah tak terduga: {argv}")

    def probe(self, host, port, name, timeout=2.5):
        if (host, port) not in self.up:
            return None
        if name.endswith(".lab"):
            return [LAB_IP] if self.lab_ok else None
        return ["93.184.216.34"]


class Runner:
    """Pengganti firewall.Runner. Memulai ulang dnsmasq tiruan: hidup bila terusan ada, sehingga pengurungan ikut teruji."""

    def __init__(self, world, dry=False, password="x", dnsmasq_comes_up=True):
        self.w, self.dry, self.password, self.said = world, dry, password, []
        self.dnsmasq_comes_up = dnsmasq_comes_up

    def say(self, *a):
        self.said.append(" ".join(map(str, a)))

    def sudo(self, desc, argv, tolerate=False, capture=False):
        self.w.sudo_calls.append(argv)
        if argv[:2] == ["/bin/launchctl", "kickstart"]:
            if D.SNIPPET.exists() and self.dnsmasq_comes_up:
                self.w.up.add((D.LISTEN_HOST, D.SYSTEM_PORT))
            else:
                self.w.up.discard((D.LISTEN_HOST, D.SYSTEM_PORT))
        return subprocess.CompletedProcess(argv, 0, "", "")

    def cleanup(self):
        pass


@pytest.fixture()
def env(tmp_path, monkeypatch):
    w = World()
    binary = tmp_path / "dnscrypt-proxy"
    binary.write_text("#!/bin/sh\n")
    binary.chmod(0o755)
    monkeypatch.setattr(D, "BINARY", str(binary))
    monkeypatch.setattr(D, "DIR", tmp_path / "doh")
    monkeypatch.setattr(D, "TOML", tmp_path / "doh" / "dnscrypt-proxy.toml")
    monkeypatch.setattr(D, "STATE", tmp_path / "doh" / "state.json")
    monkeypatch.setattr(D, "SNIPPET", tmp_path / "dnsmasq.d" / "macminiops-doh.conf")
    monkeypatch.setattr(D, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(D, "LOG", tmp_path / "log" / "doh.log")

    def launchctl(op, target="", plist=""):
        w.launch.append((op, target, plist))
        label = target.split("/")[-1]
        if op == "bootstrap":
            lbl = plist.rsplit("/", 1)[-1][: -len(".plist")]
            w.agents.add(lbl)
            if lbl == D.LABEL:
                w.up.add((D.LISTEN_HOST, D.UPSTREAM_PORT))
        elif op == "bootout":
            w.agents.discard(label)
            if label == D.LABEL:
                w.up.discard((D.LISTEN_HOST, D.UPSTREAM_PORT))
        rc = 0 if op != "print" or label in w.agents else 1
        return subprocess.CompletedProcess([op], rc, "", "")

    monkeypatch.setattr(D, "_launchctl", launchctl)
    return w


def on(w, **kw):
    return D.doh_on(kw.pop("runner", Runner(w)), kw.pop("provider", "cloudflare"), run=w.run, sleep=lambda s: None, probe=w.probe)


# ----------------------------------------------------------------- paket DNS


def reply(ident, ips, rcode=0, qname="example.com", compress=True):
    q = b"".join(bytes([len(p)]) + p.encode() for p in qname.split(".")) + b"\x00" + struct.pack(">HH", 1, 1)
    out = struct.pack(">HHHHHH", ident, 0x8180 | rcode, 1, len(ips), 0, 0) + q
    for ip in ips:
        name = b"\xc0\x0c" if compress else q[:-4]
        out += name + struct.pack(">HHIH", 1, 1, 60, 4) + bytes(int(x) for x in ip.split("."))
    return out


def test_build_query_and_parse_reply_roundtrip():
    q = D.build_query("example.com", 0x1234)
    assert q[:2] == b"\x12\x34" and q.endswith(struct.pack(">HH", 1, 1))
    assert D.parse_a(reply(0x1234, ["1.2.3.4", "5.6.7.8"]), 0x1234) == ["1.2.3.4", "5.6.7.8"]
    assert D.parse_a(reply(0x1234, ["9.9.9.9"], compress=False), 0x1234) == ["9.9.9.9"]


@pytest.mark.parametrize(
    "data,why", [(b"", "kosong"), (b"\x00" * 5, "terlalu pendek"), (reply(1, ["1.1.1.1"])[:-3], "terpotong"), (reply(1, ["1.1.1.1"], rcode=3), "NXDOMAIN"), (reply(2, ["1.1.1.1"]), "id beda")]
)
def test_parse_a_rejects_bad_packets(data, why):
    assert D.parse_a(data, 1) is None, why


def test_parse_a_rejects_a_query_packet_posing_as_reply():
    assert D.parse_a(D.build_query("example.com", 7), 7) is None


def test_stamp_decodes_to_the_requested_provider():
    s = D.make_stamp("1.1.1.1", "cloudflare-dns.com", "/dns-query")
    assert s.startswith("sdns://")
    raw = base64.urlsafe_b64decode(s[7:] + "=" * (-len(s[7:]) % 4))
    assert raw[0] == 0x02 and raw[1:9] == b"\x00" * 8
    n = raw[9]
    assert raw[10 : 10 + n] == b"1.1.1.1" and raw[10 + n] == 0
    rest = raw[11 + n :]
    h = rest[0]
    assert rest[1 : 1 + h] == b"cloudflare-dns.com"
    p = rest[1 + h :]
    assert p[1 : 1 + p[0]] == b"/dns-query"


@pytest.mark.parametrize("prov", sorted(D.PROVIDERS))
def test_toml_pins_listen_address_provider_and_bootstrap(prov):
    t = D.render_toml(prov)
    ip, host, _ = D.PROVIDERS[prov]
    assert "listen_addresses = ['127.0.0.1:5053']" in t
    assert f"bootstrap_resolvers = ['{ip}:53']" in t
    assert "ignore_system_dns = true" in t
    assert D.make_stamp(*D.PROVIDERS[prov]) in t
    assert "0.0.0.0" not in t  # tidak pernah terbuka ke jaringan


@pytest.mark.parametrize("prov", sorted(D.PROVIDERS))
def test_snippet_tries_local_doh_first_and_falls_back_to_plain_dns_of_the_same_provider(prov):
    lines = [ln for ln in D.render_snippet(prov).splitlines() if ln and not ln.startswith("#")]
    assert lines == ["strict-order", "server=127.0.0.1#5053", f"server={D.PROVIDERS[prov][0]}"]


def test_snippet_never_forwards_to_a_provider_other_than_the_chosen_one():
    assert "9.9.9.9" not in D.render_snippet("cloudflare") and "8.8.8.8" not in D.render_snippet("cloudflare")


# ----------------------------------------------------------------- menyalakan


def test_on_happy_path_changes_dns_once_after_chain_is_proven(env):
    steps = on(env)
    assert steps == ["paket", "dnscrypt-proxy", "doh menjawab", "dnsmasq", "rantai ok", "dns sistem"]
    assert env.dns == {"Wi-Fi": ["127.0.0.1"], "Ethernet": ["127.0.0.1"], "Thunderbolt Bridge": ["127.0.0.1"]}
    assert env.sudo_calls == [["/bin/launchctl", "kickstart", "-k", D.DNSMASQ_LABEL]]  # satu-satunya langkah sudo
    st = D.load_state()
    assert st["enabled"] and st["provider"] == "cloudflare"
    assert st["services"]["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and st["services"]["Ethernet"] == []
    assert D.SNIPPET.read_text() == D.render_snippet("cloudflare")
    assert {D.LABEL, D.GUARD_LABEL} <= env.agents


def test_on_state_and_config_files_are_private(env):
    on(env)
    assert oct(D.STATE.stat().st_mode & 0o777) == "0o600"
    assert oct(D.TOML.stat().st_mode & 0o777) == "0o600"
    assert oct(D.DIR.stat().st_mode & 0o777) == "0o700"


def test_on_never_touches_dns_before_the_chain_answers(env):
    order = []
    orig = env.run

    def spy(argv, timeout=30):
        if "-setdnsservers" in argv:
            order.append(("set", (D.LISTEN_HOST, D.SYSTEM_PORT) in env.up))
        return orig(argv, timeout)

    D.doh_on(Runner(env), "cloudflare", run=spy, sleep=lambda s: None, probe=env.probe)
    assert order and all(chain_up for _, chain_up in order)


def test_on_doh_that_never_answers_changes_nothing_and_asks_no_password(env, monkeypatch):
    monkeypatch.setattr(D, "_launchctl", lambda *a: subprocess.CompletedProcess(list(a), 0, "", ""))  # agen tidak pernah membuka port
    with pytest.raises(D.DohError, match="tidak menjawab lewat DoH"):
        on(env)
    assert env.sudo_calls == []
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]
    assert not D.SNIPPET.exists() and not D.load_state()["enabled"]


def test_on_dnsmasq_not_coming_back_rolls_everything_back(env):
    with pytest.raises(D.DohError, match="diurungkan"):
        on(env, runner=Runner(env, dnsmasq_comes_up=False))
    assert not D.SNIPPET.exists()
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and env.dns["Ethernet"] == []
    assert D.LABEL not in env.agents and not D.load_state()["enabled"]
    assert len(env.sudo_calls) == 2  # mulai ulang + mulai ulang lagi tanpa terusan


def test_on_lab_names_that_stop_resolving_roll_back(env):
    env.lab_ok = False
    with pytest.raises(D.DohError, match=r"\*\.lab"):
        on(env)
    assert not D.SNIPPET.exists() and env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]


def test_on_failure_midway_restores_services_already_changed(env):
    env.fail_set = "Thunderbolt Bridge"  # urutan: Wi-Fi, Ethernet berhasil lebih dulu
    with pytest.raises(D.DohError, match="gagal mengatur DNS"):
        on(env)
    assert env.dns == {"Wi-Fi": ["1.1.1.1", "1.0.0.1"], "Ethernet": [], "Thunderbolt Bridge": []}
    assert not D.SNIPPET.exists() and not D.load_state()["enabled"]


def test_on_twice_is_refused_without_side_effects(env):
    on(env)
    n = len(env.calls)
    with pytest.raises(D.DohError, match="sudah menyala"):
        on(env)
    assert len(env.calls) == n and len(env.sudo_calls) == 1


def test_on_unknown_provider_is_rejected_before_anything(env):
    with pytest.raises(D.DohError, match="tidak dikenal"):
        on(env, provider="evil.example")
    assert env.calls == [] and env.sudo_calls == []


def test_on_dry_run_writes_nothing_and_plans_one_sudo_step(env):
    r = Runner(env, dry=True)
    assert on(env, runner=r) == ["dry-run"]
    assert env.calls == [] and env.launch == [] and not D.DIR.exists() and not D.SNIPPET.exists()
    assert any("kickstart" in " ".join(a) for a in [x for x in env.sudo_calls]) or r.said


def test_on_installs_the_package_when_missing_and_fails_loudly(env, monkeypatch):
    monkeypatch.setattr(D, "BINARY", str(D.DIR.parent / "tidak-ada"))
    env.brew_rc = 1
    with pytest.raises(D.DohError, match="gagal dipasang"):
        on(env)
    assert any(c[0].endswith("brew") for c in env.calls) and env.sudo_calls == []


# ----------------------------------------------------------------- mematikan dan penjaga


def test_off_restores_every_service_exactly(env):
    on(env)
    restored = D.doh_off(run=env.run)
    assert env.dns == {"Wi-Fi": ["1.1.1.1", "1.0.0.1"], "Ethernet": [], "Thunderbolt Bridge": []}
    assert sorted(restored) == ["Ethernet", "Thunderbolt Bridge", "Wi-Fi"]
    st = D.load_state()
    assert not st["enabled"] and st["services"] == {}
    assert D.LABEL not in env.agents and D.GUARD_LABEL not in env.agents


def test_off_without_password_needs_no_sudo_and_keeps_the_forward_snippet(env):
    on(env)
    env.sudo_calls.clear()
    D.doh_off(run=env.run)
    assert env.sudo_calls == [] and D.SNIPPET.exists()


def test_off_with_password_also_removes_the_snippet_and_restarts_dnsmasq(env):
    on(env)
    env.sudo_calls.clear()
    D.doh_off(run=env.run, runner=Runner(env), sleep=lambda s: None)
    assert not D.SNIPPET.exists() and len(env.sudo_calls) == 1


def test_off_when_never_enabled_is_harmless(env):
    assert D.doh_off(run=env.run) == []
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]


def test_off_survives_an_adapter_that_disappeared(env):
    on(env)
    env.fail_set = "Ethernet"
    restored = D.doh_off(run=env.run)
    assert "Ethernet" not in restored and "Wi-Fi" in restored


def test_guard_is_idle_when_disabled_and_clears_itself(env):
    assert D.guard_once(run=env.run, probe=env.probe, sleep=lambda s: None) == "idle"


def test_guard_ok_while_the_chain_answers(env):
    on(env)
    assert D.guard_once(run=env.run, probe=env.probe, sleep=lambda s: None) == "ok"
    assert D.load_state()["enabled"]


def guard(env, at, up=(), plain=True):
    """Satu putaran penjaga pada detik `at`; `up` = rantai menjawab."""

    def probe(host, port, name, timeout=0):
        ok = bool(up) if host == D.LISTEN_HOST else plain
        return ["1.2.3.4"] if ok else None

    return D.guard_once(run=env.run, probe=probe, sleep=lambda s: None, now=lambda: at)


def test_guard_falls_back_only_after_the_grace_and_comes_back_by_itself(env, capsys):
    on(env)
    assert guard(env, 100) == "waiting" and guard(env, 130) == "waiting"
    assert env.dns["Wi-Fi"] == [D.LISTEN_HOST]
    assert guard(env, 100 + D.GRACE) == "held" and guard(env, 200) == "held"
    st = D.load_state()
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and env.dns["Ethernet"] == [] and st["enabled"] and st["held"]
    assert D.GUARD_LABEL in env.agents and D.LABEL in env.agents, "penjaga harus tetap hidup untuk menyalakannya lagi"
    assert D.status(run=env.run, probe=env.probe)["held"]
    assert guard(env, 230, up=True) == "restored"
    st = D.load_state()
    assert set(map(tuple, env.dns.values())) == {(D.LISTEN_HOST,)} and "held" not in st and st["services"]["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]
    assert "sementara" in capsys.readouterr().out


def test_guard_changes_nothing_while_the_network_is_not_ready(env):
    """Regresi 2026-12-23: sesudah Mac dimulai ulang jaringan belum siap, dan penjaga mematikan DNS terenkripsi untuk seterusnya."""
    on(env)
    for at in (0, 15, 60, 600):
        assert guard(env, at, plain=False) == "offline"
    assert env.dns["Wi-Fi"] == [D.LISTEN_HOST] and D.load_state()["enabled"]
    assert guard(env, 615, up=True) == "ok"


def test_guard_counts_the_grace_again_after_an_answer(env):
    on(env)
    assert guard(env, 100) == "waiting" and guard(env, 115, up=True) == "ok"
    assert guard(env, 100 + D.GRACE) == "waiting"


def test_turning_off_while_held_keeps_the_original_dns(env):
    on(env)
    guard(env, 0), guard(env, 1), guard(env, 1 + D.GRACE + 1)
    D.doh_off(run=env.run)
    st = D.load_state()
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and not st["enabled"] and "held" not in st
    assert guard(env, 500, up=True) == "idle" and env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]


def test_guard_tolerates_a_blip(env):
    on(env)
    answers = iter([None, ["1.2.3.4"]])
    assert D.guard_once(run=env.run, probe=lambda *a, **k: next(answers), sleep=lambda s: None) == "ok"
    assert D.load_state()["enabled"]


# ----------------------------------------------------------------- uji, status, validasi


def test_test_flags_interception_and_masks_addresses(env):
    seen = {("1.1.1.1", 53): ["182.0.193.31"], (D.LISTEN_HOST, D.UPSTREAM_PORT): ["104.22.225.71"], (D.LISTEN_HOST, D.SYSTEM_PORT): ["104.22.225.71"]}
    r = D.test("cloudflare", probe=lambda h, p, n, t=0: seen.get((h, p)))
    assert r["intercepted"] and r["system_uses_doh"]
    assert (r["plain"], r["doh"]) == ("182.0.*.*", "104.22.*.*")
    assert "193" not in str(r) and "225" not in str(r)


def test_test_not_intercepted_when_both_paths_agree():
    r = D.test("cloudflare", probe=lambda h, p, n, t=0: ["104.22.1.1"])
    assert not r["intercepted"]


def test_test_cannot_claim_interception_without_a_doh_answer():
    r = D.test("cloudflare", probe=lambda h, p, n, t=0: ["182.0.1.1"] if p == 53 and h == "1.1.1.1" else None)
    assert not r["intercepted"] and r["doh"] == ""


def test_test_rejects_unknown_provider():
    with pytest.raises(D.DohError):
        D.test("evil.example")


def test_status_shape_and_ours_flag(env):
    on(env)
    s = D.status(run=env.run, probe=env.probe)
    assert s["enabled"] and s["agent"] and s["guard"] and s["snippet"] and s["upstream_ok"] and s["system_ok"]
    assert {x["name"]: x["ours"] for x in s["services"]} == {"Wi-Fi": True, "Ethernet": True, "Thunderbolt Bridge": True}
    assert s["providers"] == list(D.PROVIDERS)


@pytest.mark.parametrize("name", ["", "-x", "a;b", "a\nb", "$(id)", "x" * 61, "Wi-Fi\x00"])
def test_set_dns_rejects_hostile_service_names(name):
    with pytest.raises(D.DohError, match="tidak valid"):
        D.set_dns(name, ["127.0.0.1"], run=lambda *a, **k: pytest.fail("tidak boleh dijalankan"))


def test_get_dns_ignores_garbage_lines():
    run = lambda argv, timeout=15: subprocess.CompletedProcess(argv, 0, "1.1.1.1\nbukan-ip\n999\n8.8.8.8\n", "")  # noqa: E731
    assert D.get_dns("Wi-Fi", run) == ["1.1.1.1", "8.8.8.8"]


def test_list_services_skips_disabled_and_note_line(env):
    assert D.list_services(env.run) == ["Wi-Fi", "Ethernet", "Thunderbolt Bridge"]


def test_install_agent_waits_for_bootout_and_retries_transient_bootstrap_error(monkeypatch, tmp_path):
    """Regresi 2026-12-16: bootstrap tepat setelah bootout gagal 'Bootstrap failed: 5: Input/output error'
    karena launchd belum selesai mencopot agen lama; diulang belasan detik kemudian berhasil."""
    calls, waits = [], []
    state = {"print_loaded": 2, "bootstrap_fail": 1}

    def launchctl(*a):
        calls.append(a[0])
        if a[0] == "print":
            state["print_loaded"] -= 1
            return subprocess.CompletedProcess(list(a), 0 if state["print_loaded"] >= 0 else 113, "", "")
        if a[0] == "bootstrap" and state["bootstrap_fail"]:
            state["bootstrap_fail"] -= 1
            return subprocess.CompletedProcess(list(a), 5, "", "Bootstrap failed: 5: Input/output error")
        return subprocess.CompletedProcess(list(a), 0, "", "")

    monkeypatch.setattr(D, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(D, "LOG", tmp_path / "log" / "doh.log")
    monkeypatch.setattr(D, "_launchctl", launchctl)
    monkeypatch.setattr(launchd, "_sleep", waits.append)
    D._install_agent(D.LABEL, D.agent_plist())
    assert calls[0] == "bootout"
    assert calls.count("print") == 3, "menunggu sampai agen lama benar-benar hilang"
    assert calls.count("bootstrap") == 2 and calls[-1] == "bootstrap"


def test_install_agent_gives_up_with_a_clear_error_after_retries(monkeypatch, tmp_path):
    def launchctl(*a):
        if a[0] == "print":
            return subprocess.CompletedProcess(list(a), 113, "", "")
        rc = 5 if a[0] == "bootstrap" else 0
        return subprocess.CompletedProcess(list(a), rc, "", "Bootstrap failed: 5: Input/output error" if rc else "")

    monkeypatch.setattr(D, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(D, "LOG", tmp_path / "log" / "doh.log")
    monkeypatch.setattr(D, "_launchctl", launchctl)
    with pytest.raises(D.DohError, match="gagal dipasang: Bootstrap failed: 5"):
        D._install_agent(D.LABEL, D.agent_plist())


def test_guard_removing_itself_deletes_its_file_before_launchd_kills_it(tmp_path, monkeypatch):
    class Killed(BaseException):
        pass

    def launchctl(*a):
        raise Killed

    monkeypatch.setattr(D, "AGENTS", tmp_path)
    monkeypatch.setattr(D, "_launchctl", launchctl)
    f = tmp_path / f"{D.GUARD_LABEL}.plist"
    f.write_text("x")
    with pytest.raises(Killed):
        D._remove_agent(D.GUARD_LABEL)
    assert not f.exists()


def test_guard_command_writes_nothing_when_nothing_happened(monkeypatch, capsys):
    import types

    monkeypatch.setattr(D, "guard_once", lambda: "ok")
    assert D.doh_cmd(types.SimpleNamespace(act="guard")) == 0
    assert capsys.readouterr().out == ""


def test_status_says_when_warp_answers_dns_instead_of_the_chosen_provider(env):
    """Regresi 2026-12-24: kartu menulis Google, padahal WARP penuh mengganti DNS macOS dan situs uji melihat Cloudflare."""
    on(env)
    assert D.status(run=env.run, probe=env.probe)["taken_by"] == ""
    env.scutil = "DNS configuration\n\nresolver #1\n  nameserver[0] : 127.0.2.2\n  nameserver[1] : 127.0.2.3\n"
    assert D.status(run=env.run, probe=env.probe)["taken_by"] == "warp"
