"""macpanel uninstall: plan, path safeguards, verified backup, order, and execution on a fake HOME (does not touch the machine)."""

import io
import json
import os
import re
import socket
import subprocess
import tarfile
import time
import types
from pathlib import Path

import pytest
from labcli import uninstall as U
from labcli.uninstall_en import translate


def make_env(tmp_path, pf=True, extra_agents=(), **extra):
    home = tmp_path / "home"
    mp = home / "MacPanel"
    brew = tmp_path / "brew"
    for d in (
        mp / "wwwroot/site1/node_modules/x",
        mp / "wwwroot/site1/public",
        mp / "server/scripts",
        mp / "notes",
        mp / "docs",
        mp / "backup",
        home / ".config/macminiops",
        brew / "var/mysql",
        brew / "var/postgresql@17",
        brew / "bin",
        brew / "etc/nginx",
        home / "Library/LaunchAgents",
        home / "Library/Logs",
        home / ".cache/macpanel",
        tmp_path / "caroot",
    ):
        d.mkdir(parents=True, exist_ok=True)
    (mp / "wwwroot/site1/public/index.php").write_text("<?php echo 1;")
    (mp / "wwwroot/site1/node_modules/x/big.js").write_text("x" * 5000)
    (mp / "notes/n.md").write_text("catatan")
    (home / ".config/macminiops/db.env").write_text("RAHASIA=1")
    (brew / "var/mysql/data").write_text("db")
    (brew / "etc/nginx/nginx.conf.default").write_text("default")
    os.symlink(mp / "server/nginx.conf", brew / "etc/nginx/nginx.conf")
    for n in (*U.PANEL_AGENTS, *U.APP_AGENTS, *U.KEEP_AGENTS, *extra_agents):
        (home / "Library/LaunchAgents" / f"{n}.plist").write_text("x")
    for n in ("panel.log", "9router.log"):
        (home / "Library/Logs" / n).write_text("log")
    (home / "pribadi.txt").write_text("jangan hapus")
    os.symlink(mp / "server/scripts/lab", brew / "bin/lab")
    return U.Env(
        home,
        mp,
        501,
        brew,
        agents=set((*U.PANEL_AGENTS, *U.APP_AGENTS, *U.KEEP_AGENTS, *extra_agents)),
        formulas={"nginx", "mysql@8.4", "colima"},
        services={"nginx", "dnsmasq", "redis"},
        pf_block=pf,
        pf_rustdesk=True,
        keychain=True,
        nginx_link=True,
        cli_links=[brew / "bin/lab"],
        mkcert_caroot=tmp_path / "caroot",
        **extra,
    )


class Rec:
    """Fake runner: records commands, runs nothing, and does not read the network or the firewall of this machine."""

    def __init__(self, fail_on=None, net=(), pending=False, tun=None):
        self.tun = tun  # fake folder of the All apps mode
        self.calls, self.fail_on, self.net, self.pending, self.asked = [], fail_on, list(net), pending, []

    def run(self, argv, sudo=False):
        self.calls.append((sudo, argv))
        return 1 if self.fail_on and self.fail_on in " ".join(argv) else 0

    def net_problems(self, stops_dns):
        self.asked.append((stops_dns, len(self.calls)))
        return self.net

    def fw_pending(self):
        return self.pending

    def tun_present(self):
        return self.tun is not None and self.tun.exists()


def fresh_dump(env):
    def f():
        ts = time.strftime("%Y%m%d-%H%M%S")
        d = env.mp / "backup/staging" / ts
        d.mkdir(parents=True)
        for n in ("mysql-all.sql.gz", "mariadb-all.sql.gz", "postgres-all.sql.gz"):
            (d / n).write_bytes(b"dump")
        (env.home / ".config/macminiops/backup-last.json").write_text(json.dumps({"ok": True, "loc": "internal", "name": ts, "at": int(time.time())}))
        return True

    return f


def test_levels_are_nested_and_protect_hermes(tmp_path):
    env = make_env(tmp_path)
    ids = {lv: [(s["op"], s["desc"]) for s in U.build_plan(env, lv, str(tmp_path / "out") if lv == 3 else None)] for lv in (1, 2, 3)}
    assert set(ids[1]) < set(ids[2]) < set(ids[3])
    for lv in (1, 2, 3):
        text = json.dumps(U.build_plan(env, lv, str(tmp_path / "out")))
        assert "hermes-dashboard" not in text, "the Hermes LaunchAgent must not be touched"
        assert "/etc/resolver" not in text and "tailscale" not in text.lower()
    p1 = json.dumps(U.build_plan(env, 1))
    assert "wwwroot" not in p1 and "brew uninstall" not in p1 and str(env.mp) not in [s.get("path") for s in U.build_plan(env, 1)]
    assert not any(s["op"] == "rm" and s["path"] == str(env.mp) for s in U.build_plan(env, 2))


def test_the_menu_bar_app_goes_with_the_panel_but_only_ours(tmp_path):
    env = make_env(tmp_path, menubar=True)
    app = env.home / U.MENUBAR_APP
    (app / "Contents").mkdir(parents=True)
    own = [env.home / f for f in U.MENUBAR_FILES]
    for f in own:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x")
    other = app.with_name("Other.app")
    other.mkdir()
    assert U.execute(env, U.build_plan(env, 1), Rec(), io.StringIO()) == 0
    assert not app.exists() and not any(f.exists() for f in own) and other.exists()
    assert not (env.home / "Library/LaunchAgents/com.macminiops.menubar.plist").exists()
    with pytest.raises(U.UninstallError):
        U.guard_path(env, env.home / "Applications")
    with pytest.raises(U.UninstallError):
        U.guard_path(env, other)
    theirs = make_env(tmp_path / "b")  # detect() found an app that is not ours, or none
    assert U.MENUBAR_APP not in json.dumps(U.build_plan(theirs, 3, str(tmp_path / "out")))


def test_detect_knows_our_menu_bar_app(tmp_path):
    import plistlib

    app = tmp_path / U.MENUBAR_APP / "Contents"
    app.mkdir(parents=True)
    look = lambda: U.detect_extra(tmp_path, tmp_path / "MacPanel", tmp_path / "brew", set(), tmp_path / "etc", tmp_path / "d", tmp_path / "l", tmp_path / "t")["menubar"]
    for ident, ours in (("com.example.x", False), ("com.macminiops.menubar", True)):
        (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": ident}))
        assert look() is ours


def test_level3_requires_safe_backup_dir(tmp_path):
    env = make_env(tmp_path)
    with pytest.raises(U.UninstallError, match="wajib"):
        U.build_plan(env, 3)
    for bad in (env.mp, env.mp / "backup", env.home / ".config/macminiops/x"):
        with pytest.raises(U.UninstallError, match="tidak boleh"):
            U.build_plan(env, 3, str(bad))
    with pytest.raises(U.UninstallError):
        U.build_plan(env, 5)


def test_order_backup_before_delete_and_mp_last(tmp_path):
    env = make_env(tmp_path)
    plan = U.build_plan(env, 3, str(tmp_path / "out"))
    ops = [(s["op"], s.get("path"), s["desc"]) for s in plan]
    ib = next(i for i, o in enumerate(ops) if o[0] == "backup")
    first_destructive = next(i for i, s in enumerate(plan) if s["phase"] in ("L3 hapus", "L3 akhir"))
    assert ib < first_destructive
    imp = next(i for i, s in enumerate(plan) if s["op"] == "rm" and s["path"] == str(env.mp))
    assert imp > max(i for i, s in enumerate(plan) if s["phase"] == "L3 hapus")
    assert all(s["phase"] == "L3 akhir" for s in plan[imp:])
    assert plan[-1]["path"].endswith("bin/lab"), "the CLI link must come last"


def paths_removed(plan):
    return {s["path"] for s in plan if s["op"] == "rm"} | {s["argv"][-1] for s in plan if s["op"] == "sudo" and s["argv"][0] == "/bin/rm"}


def show(env, level, plan):
    out = io.StringIO()
    U.print_plan(plan, level, out=out, env=env)
    return out.getvalue()


def test_level1_keeps_every_part_that_enforces_the_rustdesk_block(tmp_path):
    env = make_env(tmp_path, fw_helper=True, fw_ports=[21118, 21119])
    plan = U.build_plan(env, 1)
    sudo = [s["argv"] for s in plan if s["op"] == "sudo"]
    assert ["/bin/launchctl", "bootout", "system/com.macminiops.fw-helper"] in sudo
    assert set(U.FW_HELPER_FILES) <= paths_removed(plan)
    assert not set(U.PF_BLOCK_FILES) & paths_removed(plan)
    assert not [a for a in sudo if "pfctl" in a[0] or "pf-block" in " ".join(a)], "no command may touch pf or its daemon"
    assert "rustdesk-lock.sh" not in json.dumps(plan)
    text = show(env, 1, plan)
    assert "termasuk RustDesk (port diblokir: 21118, 21119): daemon com.macminiops.pf-block" in text.split("Tetap ada")[1]


def test_level2_removes_the_block_and_names_the_ports_that_open(tmp_path):
    env = make_env(tmp_path, fw_helper=True, fw_ports=[5000, 21118], pf_backups=["/etc/pf.macminiops.conf.bak.1"])
    plan = U.build_plan(env, 2)
    argvs = [s.get("argv") for s in plan]
    assert argvs.index(["/bin/launchctl", "bootout", "system/com.macminiops.pf-block"]) < argvs.index(["/sbin/pfctl", "-f", "/etc/pf.conf"]) < argvs.index(["/bin/rm", "-f", U.PF_CONF])
    assert {*U.PF_BLOCK_FILES, "/etc/pf.macminiops.conf.bak.1"} <= paths_removed(plan)
    assert "terbuka lagi ke jaringan rumah: 5000, 21118" in show(env, 2, plan)
    env.pf_block = env.pf_rustdesk = env.fw_helper = False
    assert not [a for a in U.build_plan(env, 2) if "pf" in json.dumps(a.get("argv", []))]


def test_every_agent_is_covered_and_unknown_ones_too(tmp_path):
    extra = ("com.macminiops.proxy.tor", "com.macminiops.proxy.vps", "com.macminiops.baru")
    env = make_env(tmp_path, extra_agents=extra)
    la = env.home / "Library/LaunchAgents"

    def left(level):
        gone = paths_removed(U.build_plan(env, level, str(tmp_path / "o")))
        return {a for a in env.agents if str(la / f"{a}.plist") not in gone}

    assert left(1) == {*U.APP_AGENTS, *U.KEEP_AGENTS, "com.macminiops.baru"}
    assert left(2) == left(3) == set(U.KEEP_AGENTS)


def test_proxy_and_dns_are_restored_and_checked_before_any_agent_goes(tmp_path):
    env = make_env(tmp_path, net=True, extra_agents=("com.macminiops.proxy.tor",))
    for level in (1, 2, 3):
        plan = U.build_plan(env, level, str(tmp_path / "o"))
        tail = [s.get("argv", [""])[1:] for s in plan]
        check = next(i for i, s in enumerate(plan) if s["op"] == "check_net")
        first = next(i for i, s in enumerate(plan) if "bootout" in s.get("argv", []) or s["op"] == "rm")
        assert tail.index(["warp", "sysproxy", "off"]) < tail.index(["doh", "off"]) < check < first
        assert not plan[tail.index(["doh", "off"])]["tolerate"] and plan[check]["stops_dns"] is (level >= 2)


@pytest.mark.parametrize("rec", [Rec(net=["proxy sistem Wi-Fi masih menunjuk ke MacPanel"]), Rec(fail_on="sysproxy off"), Rec(fail_on="doh off"), Rec(pending=True)])
def test_unsafe_network_or_pending_firewall_change_stops_before_any_removal(tmp_path, rec):
    env = make_env(tmp_path, net=True, fw_helper=True)
    before = sorted(p.name for p in (env.home / "Library/LaunchAgents").iterdir())
    out = io.StringIO()
    assert U.execute(env, U.build_plan(env, 1), rec, out) == 1
    assert "GAGAL" in out.getvalue() and not [a for _, a in rec.calls if "bootout" in a or a[0] == "/bin/rm"]
    assert sorted(p.name for p in (env.home / "Library/LaunchAgents").iterdir()) == before


def test_tun_is_the_first_step_and_blocks_everything_until_it_is_gone(tmp_path):
    fake = tmp_path / "MacPanelTun"
    fake.mkdir()
    env = make_env(tmp_path, net=True, fw_helper=True, daemons=[U.TUN_DAEMON])
    detect = lambda: U.detect_extra(env.home, env.mp, env.brew, set(), tmp_path / "etc", tmp_path / "daemons", tmp_path / "lx", tun=fake)["tun"]  # noqa: E731
    assert detect() is True
    env.tun = True
    before = sorted(p.name for p in (env.home / "Library/LaunchAgents").iterdir())
    for level in (1, 2, 3):
        plan = U.build_plan(env, level, str(tmp_path / "o"))
        assert plan[0]["op"] == "check_tun"
        text = show(env, level, plan)
        assert "1. [Anda jalankan]" in text and "sudo /bin/bash /Library/MacPanelTun/remove.sh" in text
        assert "lepas dengan caranya sendiri" not in text, "one hint, not two"
        rec, out = Rec(tun=fake), io.StringIO()
        assert U.execute(env, plan, rec, out) == 1
        assert rec.calls == [] and "remove.sh" in out.getvalue()
    assert sorted(p.name for p in (env.home / "Library/LaunchAgents").iterdir()) == before
    assert not [s for s in U.build_plan(env, 4) if s["op"] == "check_tun"]
    fake.rmdir()
    assert detect() is False
    assert U.execute(env, U.build_plan(env, 1), Rec(tun=fake), io.StringIO()) == 0
    env.tun = False
    assert "MacPanelTun" not in json.dumps(U.build_plan(env, 3, str(tmp_path / "o")))


def test_tun_installed_after_the_plan_still_stops_before_mihomo(tmp_path):
    env = make_env(tmp_path)
    rec = Rec(tun=tmp_path)
    assert U.execute(env, U.build_plan(env, 1), rec, io.StringIO()) == 1
    assert not [a for _, a in rec.calls if "bootout" in a]
    assert (env.home / "Library/LaunchAgents/com.macminiops.mihomo.plist").exists()


def test_cmd_apply_with_tun_stops_before_asking_anything(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path, tun=True)
    monkeypatch.setattr(U, "detect", lambda: env)
    monkeypatch.setattr(U, "execute", lambda *a, **k: pytest.fail("must not be run"))
    monkeypatch.setattr(U.subprocess, "run", lambda *a, **k: pytest.fail("must not ask for sudo"))
    assert U.uninstall_cmd(args(level=1, apply=True, yes=True)) == 1
    assert "sudo /bin/bash /Library/MacPanelTun/remove.sh" in capsys.readouterr().err
    assert U.uninstall_cmd(args(level=1)) == 0


ID_WORDS = re.compile(
    r"\b(dan|yang|tidak|hapus|hentikan|lepas|dari|ke|di|ada|tetap|berkas|pengaturan|layanan|sudah|belum|jalankan|kembalikan|lalu|bila|dengan|tanpa|tautan|situs|paket|tingkat|langkah|aturan)\b", re.I
)


def test_english_plan_has_no_indonesian_left(tmp_path, monkeypatch):
    monkeypatch.setattr(U, "LANG", "en")
    env = make_env(
        tmp_path,
        net=True,
        tun=True,
        fw_helper=True,
        fw_ports=[21118],
        doh_snippet=True,
        webrtc=True,
        tunnels=["toko"],
        domain="contoh.com",
        workers=["com.lab.x", "com.lab.isolate.toko", "com.lab.preview.toko-b"],
        isolated=True,
        forms=["/opt/homebrew/var/run/macpanel-inspect"],
        lists=True,
        resolvers=["lab"],
        daemons=["com.macminiops.other"],
        leftovers=["a.bak"],
        colima_data=True,
        panel_site=True,
        menubar=True,
    )
    for level in (1, 2, 3, 4):
        plan = U.build_plan(env, level, str(tmp_path / "o"))
        for s in plan:
            assert translate(s["desc"]) and translate(s["phase"]), s["desc"]
        for k in U.kept(env, level, plan):
            assert translate(k), k
        text = show(env, level, plan).replace("macpanel warp app off", "")
        assert not ID_WORDS.search(text), ID_WORDS.search(text)
    assert all(translate(u) for u in U.UNTOUCHED)


def test_every_uninstall_error_and_prompt_has_english():
    src = Path(U.__file__).read_text()
    found = re.findall(r'(?:UninstallError|out\.append|\bT)\(\s*f?"((?:[^"\\]|\\.)*)"', src)
    assert len(found) > 40
    found = [re.sub(r"\{[^{}]*\}", "7", m) for m in found if re.search("[a-z]", m)]
    missing = [m for m in found if not (translate(m) or translate(m + "7"))]
    # the only one built from sentence fragments; its full version is checked by the plan test above
    assert [m for m in missing if not m.startswith("blokir port dari jaringan rumah7")] == []


def test_english_failure_translates_the_reason_too(tmp_path, monkeypatch):
    monkeypatch.setattr(U, "LANG", "en")
    env, out = make_env(tmp_path, net=True), io.StringIO()
    assert U.execute(env, U.build_plan(env, 1), Rec(net=["proxy sistem Wi-Fi masih menunjuk ke MacPanel", "DNS Wi-Fi belum dikembalikan ke pengaturan semula"]), out) == 1
    last = out.getvalue().strip().splitlines()[-1]
    assert last.startswith("FAILED at step") and "Wi-Fi system proxy still points to MacPanel; the Wi-Fi DNS has not been restored" in last
    assert not ID_WORDS.search(out.getvalue())


def test_net_problems_reads_only(monkeypatch, tmp_path):
    from labcli import securedns

    state = tmp_path / "state.json"
    monkeypatch.setattr(securedns, "STATE", state)
    seen = []

    def run(server="", dns="There aren't any DNS Servers set", on="No", services="catatan\nWi-Fi"):
        def f(argv, timeout=0):
            seen.append(argv[1])
            text = {"-listallnetworkservices": services, "-getsocksfirewallproxy": f"Enabled: {on}\nServer: {server}\nPort: 40300\n", "-getdnsservers": dns}[argv[1]]
            return types.SimpleNamespace(returncode=0, stdout=text, stderr="")

        return f

    assert U.net_problems(True, run()) == []
    assert "proxy sistem Wi-Fi" in U.net_problems(False, run("127.0.0.1", on="Yes"))[0]
    assert U.net_problems(False, run(dns="127.0.0.1")) == [], "level 1: dnsmasq must keep running"
    assert "dnsmasq akan dihentikan" in U.net_problems(True, run(dns="127.0.0.1"))[0]
    state.write_text(json.dumps({"enabled": False, "services": {"Wi-Fi": []}}))
    assert "belum dikembalikan" in U.net_problems(False, run())[0]
    assert U.net_problems(False, run(services="")), "unreadable does not mean safe"
    assert all(a.startswith(("-get", "-list")) for a in seen)


def add_worker(env, name="com.lab.job.laporan", text="definisi"):
    f = env.home / "Library/LaunchAgents" / f"{name}.plist"
    f.write_text(text)
    env.workers = [name]
    return f


def test_workers_keep_running_at_level1_and_are_saved_at_level2(tmp_path):
    env = make_env(tmp_path)
    src = add_worker(env)
    assert "com.lab.job" not in json.dumps(U.build_plan(env, 1))
    assert "worker dan cron tetap berjalan: com.lab.job.laporan" in show(env, 1, U.build_plan(env, 1))
    saved = U.saved_dir(env) / src.name
    for text, want in (("definisi", saved), ("definisi", saved), ("versi baru", saved.with_name("com.lab.job.laporan.2.plist"))):
        src.write_text(text)
        assert U.execute(env, U.build_plan(env, 2), Rec(), io.StringIO()) == 0
        assert not src.exists() and want.read_text() == text
    assert saved.read_text() == "definisi", "the old version must not be overwritten"
    assert oct(saved.stat().st_mode & 0o777) == "0o600"


def test_test_copies_are_named_and_stopped(tmp_path):
    env = make_env(tmp_path)
    add_worker(env, "com.lab.preview.toko-b")
    one = show(env, 1, U.build_plan(env, 1))
    assert "salinan uji tetap berjalan: toko-b" in one and "worker dan cron tetap berjalan" not in one
    plan = U.build_plan(env, 2)
    assert "salinan uji berhenti; folder dan databasenya tetap ada: toko-b" in show(env, 2, plan)
    assert [s["path"] for s in plan if s["op"] == "rm" and s["path"].endswith("macpanel-preview")] == [str(env.brew / "var/run/macpanel-preview")]
    assert [s for s in plan if s["op"] == "exec" and s["argv"][1:2] == ["bootout"] and s["argv"][-1].endswith("com.lab.preview.toko-b")]
    assert "databasenya tidak" in show(env, 3, U.build_plan(env, 3, backup_dir=tmp_path / "b"))


def test_isolated_sites_are_named_and_leave_nothing(tmp_path):
    env = make_env(tmp_path)
    add_worker(env, "com.lab.isolate.toko")
    one = show(env, 1, U.build_plan(env, 1))
    assert "situs terisolasi tetap berjalan: toko" in one and "worker dan cron tetap berjalan" not in one
    places = [str(env.brew / "var/run/macpanel-site"), str(env.home / "Library/Caches/macpanel-bait")]
    removed = lambda e, level: [s["path"] for s in U.build_plan(e, level) if s["op"] == "rm" and s["path"] in places]
    assert removed(env, 2) == places and removed(env, 1) == []
    app = make_env(tmp_path / "app")  # a site with an app of its own has no agent for PHP
    assert removed(app, 2) == []
    app.isolated = True
    left = [app.brew / "var/run/macpanel-site", app.home / "Library/Caches/macpanel-bait"]
    for p in left:
        p.mkdir(parents=True)
    assert U.execute(app, U.build_plan(app, 2), Rec(), io.StringIO()) == 0
    assert not any(p.exists() for p in left)


def test_what_looks_at_forms_goes_with_the_panel(tmp_path):
    """The program is part of the panel, and its log has addresses of visitors. Carried out to the end in a fake home, also when sites are isolated."""
    for name, isolated in (("a", False), ("b", True)):
        env = make_env(tmp_path / name)
        left = [
            env.mp / "server/inspect/config.json",
            env.brew / "var/run/macpanel-inspect/ask.sock",
            env.brew / "var/log/nginx/macpanel-forms.log",
            env.brew / "var/log/nginx/macpanel-forms.log.1.gz",
        ]
        bait, stays = env.home / "Library/Caches/macpanel-bait", env.brew / "var/log/nginx/macpanel-sites.log"
        for p in (*left, stays):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x")
        bait.mkdir(parents=True)
        env.forms, env.isolated = U.detect_extra(env.home, env.mp, env.brew, env.agents, tun=tmp_path / "tun")["forms"], isolated
        assert len(env.forms) == 4 and "com.macminiops.inspect" in env.agents
        run = Rec()
        plan = U.build_plan(env, 1)
        assert U.execute(env, plan, run, io.StringIO()) == 0
        assert not any(p.exists() for p in left) and stays.exists() and bait.exists() == isolated
        assert (False, ["/bin/launchctl", "bootout", "gui/501/com.macminiops.inspect"]) in run.calls and not (env.home / "Library/LaunchAgents/com.macminiops.inspect.plist").exists()
        paths = [s.get("path", "") for s in plan]
        assert paths.index(str(env.home / "Library/LaunchAgents/com.macminiops.inspect.plist")) < paths.index(env.forms[0]), "stopped first"
    assert not [s for s in U.build_plan(make_env(tmp_path / "c"), 3, str(tmp_path / "o")) if "formulir" in s["desc"]]


def test_the_lists_of_bad_addresses_leave_nginx_before_the_panel_does(tmp_path):
    """The sites go on without the panel at level 1. Nobody would download the lists again, and nginx would refuse the people who get those addresses later."""
    env = make_env(tmp_path / "a", panel_site=True)
    there = lambda e: U.detect_extra(e.home, e.mp, e.brew, e.agents, tun=tmp_path / "tun")["lists"]
    assert there(env) is False and not [s for s in U.build_plan(env, 1) if "lists" in s.get("argv", ())]
    f = env.mp / "server/nginx/guard/lists/all.conf"
    f.parent.mkdir(parents=True)
    f.write_text("")
    env.lists = there(env)
    for level in (1, 2, 3):
        plan = U.build_plan(env, level, str(tmp_path / "o"))
        at = [i for i, s in enumerate(plan) if s.get("argv", ())[1:] == ["waf", "lists", "set", "--off"]]
        assert len(at) == 1 and plan[at[0]]["tolerate"] and at[0] < next(i for i, s in enumerate(plan) if s["op"] == "panel_site")


def test_save_agent_refuses_other_files(tmp_path):
    env = make_env(tmp_path)
    la = env.home / "Library/LaunchAgents"
    for src, dest in ((la / "com.macminiops.panel.plist", U.saved_dir(env) / "x.plist"), (add_worker(env), tmp_path / "x.plist"), (env.home / "pribadi.txt", U.saved_dir(env) / "p")):
        with pytest.raises(U.UninstallError):
            U.save_agent(env, src, dest)
        assert src.exists()


def test_level3_backs_up_while_databases_run_and_includes_workers(tmp_path):
    env = make_env(tmp_path)
    env.services |= {"postgresql@17"}
    add_worker(env)
    plan = U.build_plan(env, 3, str(tmp_path / "out"))
    text = [s["desc"] for s in plan]
    at = next(i for i, s in enumerate(plan) if s["op"] == "backup")
    for d in ("hentikan LaunchAgent com.macminiops.mariadb", "hentikan dan lepas layanan brew postgresql@17", "hentikan Docker/Colima (VM)"):
        assert text.index(d) > at, d
    assert text.index("hentikan dan lepas layanan brew nginx") < at
    assert U.execute(env, plan, Rec(), io.StringIO(), lab_backup=fresh_dump(env)) == 0
    bk = next((tmp_path / "out").glob("macpanel-final-*"))
    with tarfile.open(bk / "server.tar.gz") as t:
        assert "server/saved-agents/com.lab.job.laporan.plist" in t.getnames()


def test_detect_extra_reads_the_machine_layout(tmp_path, monkeypatch):
    env = make_env(tmp_path)
    etc, daemons, lx = tmp_path / "etc", tmp_path / "daemons", tmp_path / "libexec"
    for d in (etc / "resolver", daemons, lx, env.home / ".config/macminiops/public", env.home / ".config/macminiops/doh"):
        d.mkdir(parents=True)
    from labcli import core

    monkeypatch.setattr(core, "active_tlds", lambda: ["lab", "lama", "test"])
    (etc / "resolver/lab").write_text("# macminiops dns-local: *.lab\nnameserver 127.0.0.1\nport 5354\n")
    (etc / "resolver/lama").write_text("nameserver 127.0.0.1\n")
    (etc / "resolver/test").write_text("nameserver 10.0.0.1\n")
    (etc / "resolver/ts.net").write_text("# macminiops dns-local\nnameserver 100.100.100.100\n")
    (etc / "macminiops-pf.ports").write_text("# catatan\n21119 tailnet\n21118 tailnet\nrusak\n")
    (etc / "pf.macminiops.conf.bak.1").write_text("")
    for n in ("fw-helper", "pf-block", "tun"):
        (daemons / f"com.macminiops.{n}.plist").write_text("")
    (env.home / ".config/macminiops/public/toko.json").write_text("{}")
    add_worker(env)
    d = U.detect_extra(env.home, env.mp, env.brew, {"com.macminiops.panel"}, etc, daemons, lx)
    assert d["fw_helper"] and d["fw_ports"] == [21118, 21119] and d["tunnels"] == ["toko"] and d["workers"] == ["com.lab.job.laporan"]
    assert d["resolvers"] == ["lab", "lama"], "ts.net belongs to Tailscale, and files MacPanel did not make must be left out"
    assert d["pf_backups"] == [str(etc / "pf.macminiops.conf.bak.1")] and d["net"] is False
    assert U.detect_extra(env.home, env.mp, env.brew, {"com.macminiops.proxy.tor"}, etc, daemons, lx)["net"] is True
    (env.home / ".config/macminiops/doh/state.json").write_text('{"enabled": true}')
    assert U.detect_extra(env.home, env.mp, env.brew, set(), etc, daemons, lx)["net"] is True
    env.daemons = d["daemons"]
    text = show(env, 3, U.build_plan(env, 3, str(tmp_path / "o")))
    assert "TIDAK dilepas perintah ini, lepas dengan caranya sendiri: com.macminiops.tun" in text


def test_plan_lists_exact_paths_and_what_stays(tmp_path):
    env = make_env(tmp_path, resolvers=["lab"], colima_data=True)
    t1, t3 = show(env, 1, U.build_plan(env, 1)), show(env, 3, U.build_plan(env, 3, str(tmp_path / "o")))
    stay1, stay3 = t1.split("Tetap ada")[1], t3.split("Tetap ada")[1]
    assert str(env.home / "Library/LaunchAgents/com.macminiops.mihomo.plist") in t1.split("Tetap ada")[0]
    for w in ("com.macminiops.mariadb", "com.macminiops.dns-local", str(env.mp), "/etc/resolver/lab", "nginx, dnsmasq"[:5], "mysql@8.4"):
        assert w in stay1, w
    assert "hapus /etc/resolver/lab" in t3 and str(env.mp) + ":" not in stay3
    assert "paket Homebrew: colima" in stay3 and ".colima" in stay3 and "mysql@8.4" not in stay3


def test_all_sudo_and_exec_steps_are_fixed_absolute_argv(tmp_path):
    env = make_env(tmp_path)
    for s in U.build_plan(env, 3, str(tmp_path / "o")):
        if s["op"] in ("sudo", "exec"):
            assert isinstance(s["argv"], list) and all(isinstance(a, str) for a in s["argv"])
            assert s["argv"][0].startswith("/"), s
            assert not any(x in s["argv"][0] for x in ("sh -c",)) and s["argv"][0] != "/bin/sh"
    plan = U.build_plan(env, 1)
    assert all(s["op"] != "sudo" or s["argv"][0].startswith("/") for s in plan)


def test_a_locked_dnsmasq_loses_its_forwarders_first_and_everything_at_level_2(tmp_path):
    from labcli import dnslock

    d = dnslock.DIR
    d.mkdir(parents=True)
    (d / "apply.sh").write_text("")
    conf = "port=53\nlisten-address=127.0.0.1,100.64.0.1\naddress=/lab/100.64.0.1\n"
    (d / "dnsmasq.conf").write_text(conf + "strict-order\nserver=127.0.0.1#5053\nserver=1.1.1.1#53\n")
    env = make_env(tmp_path, daemons=["com.macminiops.dnsmasq"])
    detect = lambda: U.detect_extra(env.home, env.mp, env.brew, set(), tmp_path / "etc", tmp_path / "daemons", tmp_path / "lx")["dns_lock"]  # noqa: E731
    env.dns_lock, env.services = detect(), {"nginx"}
    plain, gone = ["/bin/bash", f"{d}/apply.sh", "set", "tld=lab", "answer=100.64.0.1", "listen=100.64.0.1"], ["/bin/bash", f"{d}/remove.sh"]
    argv = lambda level: [s["argv"] for s in U.build_plan(env, level, str(tmp_path / "o")) if s["op"] == "sudo" and str(d) in str(s["argv"])]  # noqa: E731
    assert argv(1) == [plain] and argv(2) == [plain, gone] and argv(3) == [plain, gone]
    stay = show(env, 1, U.build_plan(env, 1)).split("Tetap ada")[1]
    assert f"dnsmasq terkunci di {d}; tetap menjawab nama lokal" in stay
    assert "lepas dengan caranya sendiri" not in show(env, 2, U.build_plan(env, 2)) and translate(f"hentikan dan hapus dnsmasq terkunci di {d}")
    (d / "dnsmasq.conf").write_text(conf)
    env.dns_lock = detect()
    assert argv(1) == [], "without forwarding there is nothing to restart"
    (d / "dnsmasq.conf").write_text(conf + "server=192.0.2.1#53\n")
    env.dns_lock = detect()
    assert argv(1) == [], "a server you chose yourself is not encrypted DNS"
    (d / "dnsmasq.conf").write_text(conf + "server=127.0.0.1#5053\nserver=1.1.1.1#53\n")
    state = env.home / ".config/macminiops/doh/state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"enabled": True, "own": ["192.0.2.1#53"]}))
    env.dns_lock = detect()
    assert argv(1) == [[*plain, "server=192.0.2.1#53"]], "and it comes back when encrypted DNS goes"
    (d / "apply.sh").unlink()
    assert detect() is None


def test_guard_path(tmp_path):
    env = make_env(tmp_path)
    for bad in (env.home, "/", env.home / "pribadi.txt", env.home / "Library", env.brew / "var", tmp_path / "lain", env.home / "MacPanel/../pribadi.txt", env.home / "Documents"):
        with pytest.raises(U.UninstallError):
            U.guard_path(env, bad)
    for ok in (env.mp, env.mp / "wwwroot", env.home / ".config/macminiops", env.brew / "var/mysql", env.home / "Library/LaunchAgents/com.macminiops.panel.plist"):
        U.guard_path(env, ok)


def test_execute_level1_leaves_data(tmp_path):
    env = make_env(tmp_path)
    out = tmp_path / "log.txt"
    with open(out, "w") as f:
        rc = U.execute(env, U.build_plan(env, 1), Rec(), f)
    assert rc == 0
    la = env.home / "Library/LaunchAgents"
    assert not (la / "com.macminiops.panel.plist").exists() and (la / "com.macminiops.9router.plist").exists()
    assert (env.mp / "wwwroot/site1/public/index.php").exists() and (env.home / ".config/macminiops/db.env").exists()
    assert os.readlink(env.brew / "etc/nginx/nginx.conf") == str(env.mp / "server/nginx.conf"), "the nginx.conf link must stay"
    assert not (env.home / "Library/Logs/panel.log").exists() and (env.home / "Library/Logs/9router.log").exists()


# ---------------------------------------------------------------- sites after level 1

REPO = Path(__file__).resolve().parents[2]
NGINX = "/opt/homebrew/bin/nginx"


def test_level1_touches_nothing_that_sites_need(tmp_path):
    env = make_env(tmp_path, panel_site=True, doh_snippet=True, workers=["com.lab.job.x"], resolvers=["lab"])
    env.services |= {"php@8.4", "mysql@8.4"}
    one, two = U.build_plan(env, 1), U.build_plan(env, 2)
    la = str(env.home / "Library/LaunchAgents")
    needed = [f"{la}/com.macminiops.dns-local.plist", f"{la}/com.macminiops.logrotate.plist", str(env.brew / "etc/nginx/nginx.conf"), str(env.home / "Library/Logs/macminiops-logrotate.log")]
    assert not set(needed) & paths_removed(one) and set(needed) <= paths_removed(two)
    text = json.dumps(one)
    for w in ("services", "restore_nginx", "/etc/resolver", "etc/nginx", "saved-agents", "com.lab.", "mkcert", "bin/lab"):
        assert w not in text, w
    # the only thing changed in server/ is panel.conf, and the only thing in dnsmasq is the forwarding for encrypted DNS
    assert [p for p in [*paths_removed(one), *(s["path"] for s in one if s["op"] == "panel_site")] if str(env.mp) in p] == [str(U.panel_conf(env.mp))]
    assert [p for p in paths_removed(one) if "dnsmasq" in p] == [str(env.brew / "etc/dnsmasq.d/macminiops-doh.conf")]
    stay = show(env, 1, one).split("Tetap ada")[1]
    for w in ("situs, tetap dilayani", str(env.brew / "etc/nginx/nginx.conf"), str(env.mp / "server/nginx"), "com.macminiops.logrotate", "/etc/resolver/lab", "com.lab.job.x"):
        assert w in stay, w
    desc = [s["desc"] for s in two]
    assert desc.index("hentikan dan lepas layanan brew nginx") < desc.index("lepas tautan nginx.conf ke ~/MacPanel") < desc.index("pulihkan nginx.conf bawaan Homebrew (bila ada)")


def test_level2_after_level1_returns_nginx_to_homebrew(tmp_path):
    env = make_env(tmp_path)
    for level in (1, 2):
        assert U.execute(env, U.build_plan(env, level), Rec(), io.StringIO()) == 0
    ngx = env.brew / "etc/nginx/nginx.conf"
    assert not ngx.is_symlink() and ngx.read_text() == "default"


def panel_site(env):
    f = U.panel_conf(env.mp)
    f.parent.mkdir(parents=True)
    f.write_text("server { panel }")
    env.panel_site = True
    return f


def test_panel_site_goes_before_the_agents_and_keeps_a_copy(tmp_path):
    env = make_env(tmp_path)
    assert U.detect_extra(env.home, env.mp, env.brew, set(), tmp_path / "e", tmp_path / "d", tmp_path / "l")["panel_site"] is False
    conf = panel_site(env)
    assert U.detect_extra(env.home, env.mp, env.brew, set(), tmp_path / "e", tmp_path / "d", tmp_path / "l")["panel_site"] is True
    (conf.parent / "toko.conf").write_text("toko")
    rec, out = Rec(), io.StringIO()
    assert U.execute(env, U.build_plan(env, 1), rec, out) == 0
    assert sorted(p.name for p in conf.parent.iterdir()) == ["toko.conf"]
    copy = next(conf.parent.parent.glob("panel.conf.bak-*"))
    assert copy.read_text() == "server { panel }" and str(copy) in out.getvalue()
    nginx = str(env.brew / "bin/nginx")
    argv = [a for _, a in rec.calls]
    test, reload = argv.index([nginx, "-t", "-q", "-c", str(env.mp / "server/nginx/nginx.conf")]), argv.index([nginx, "-s", "reload"])
    assert test < reload < next(i for i, a in enumerate(argv) if "bootout" in a)
    assert U.execute(env, U.build_plan(env, 1), Rec(), out) == 0, "must be safe to repeat"


def test_broken_nginx_config_stops_level1_but_not_level2(tmp_path):
    env = make_env(tmp_path)
    conf, out, rec = panel_site(env), io.StringIO(), Rec(fail_on="nginx -t")
    assert U.execute(env, U.build_plan(env, 1), rec, out) == 1
    assert conf.read_text() == "server { panel }" and "Situs panel dikembalikan" in out.getvalue()
    assert not [a for _, a in rec.calls if "bootout" in a or "reload" in a], "nothing may be unloaded yet"
    assert U.execute(env, U.build_plan(env, 2), Rec(fail_on="nginx -t"), out) == 0 and not conf.exists()


def sandbox_addsite(env, tmp_path, local=str):
    """addsite.sh from this repo with a fake Homebrew prefix; mkcert is replaced by openssl, nginx follows brew/bin/nginx."""
    (env.brew / "etc/nginx/certs").mkdir(parents=True, exist_ok=True)
    (env.mp / "server/tld").write_text("lab\n")
    for d in ("sites", "snippets", "public"):
        (env.mp / "server/nginx" / d).mkdir(parents=True, exist_ok=True)
    for f in ("proxy.conf", "tailnet_only.conf"):
        (env.mp / "server/nginx/snippets" / f).write_text((REPO / "nginx/snippets" / f).read_text())
    mk = env.brew / "bin/mkcert"
    mk.write_text('#!/bin/bash\nexec openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=tes -out "$2" -keyout "$4" 2>/dev/null\n')
    mk.chmod(0o755)
    sh = tmp_path / "addsite.sh"
    sh.write_text(local((REPO / "cli/addsite.sh").read_text().replace("/opt/homebrew", str(env.brew))))

    def run(*a):
        r = subprocess.run(["/bin/bash", str(sh), *map(str, a)], capture_output=True, text=True, env={**os.environ, "MACPANEL_HOME": str(env.mp), "HOME": str(env.home)})
        assert r.returncode == 0, r.stdout + r.stderr

    return run


def test_reinstall_after_level1_keeps_the_device_list(tmp_path):
    env = make_env(tmp_path)
    ng = env.brew / "bin/nginx"
    ng.write_text("#!/bin/bash\nexit 0\n")
    ng.chmod(0o755)
    add = sandbox_addsite(env, tmp_path)
    conf, devices = U.panel_conf(env.mp), env.mp / "server/nginx/snippets/panel_devices.conf"
    add("panel", "9100")
    assert conf.read_text().count("snippets/tailnet_only.conf;") == 2, "first installation: there is no device list yet"
    devices.write_text("allow 100.64.0.2;\ndeny all;\n")
    env.panel_site = True
    assert U.execute(env, U.build_plan(env, 1), Rec(), io.StringIO()) == 0
    assert devices.exists() and not conf.exists()
    add("panel", "9100")
    assert conf.read_text().count("snippets/panel_devices.conf;") == 2 and "tailnet_only" not in conf.read_text()
    add("toko", "3000")
    assert (conf.parent / "toko.conf").read_text().count("snippets/tailnet_only.conf;") == 2


@pytest.mark.skipif(not os.access(NGINX, os.X_OK), reason="nginx from Homebrew is not installed")
def test_sites_are_served_after_level1_and_an_nginx_restart(tmp_path):
    """A real nginx on a random port with its own folder. Its wrapper always passes -c, so this machine's nginx is never touched."""
    env = make_env(tmp_path)
    link, main = env.brew / "etc/nginx/nginx.conf", env.mp / "server/nginx/nginx.conf"
    ng = env.brew / "bin/nginx"
    ng.write_text(f'#!/bin/bash\ncase " $* " in *" -c "*) ;; *) set -- -c {link} "$@";; esac\nexec {NGINX} -e {tmp_path}/error.log "$@"\n')
    ng.chmod(0o755)
    ports = []
    socks = [socket.socket() for _ in range(2)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
        ports.append(s.getsockname()[1])
    for s in socks:
        s.close()

    def local(text):
        text = re.sub(r"listen \[::\]:\d+[^;]*;", "", text)
        return re.sub(r"listen 80\b", f"listen 127.0.0.1:{ports[0]}", re.sub(r"listen 443\b", f"listen 127.0.0.1:{ports[1]}", text))

    add = sandbox_addsite(env, tmp_path, local)  # random ports from the script onward: 80 and 443 are never requested
    temp = "".join(f"{k}_temp_path {tmp_path}/t_{k};" for k in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    conf = (REPO / "nginx/nginx.conf").read_text().replace("__HOME__/MacPanel", str(env.mp)).replace("__ROOT__", str(env.mp))
    main.write_text(f"pid {tmp_path}/nginx.pid;\n" + local(conf).replace("http {", f"http {{ access_log off; {temp}", 1))
    link.unlink()
    link.symlink_to(main)
    (env.mp / "wwwroot/site1/public/index.html").write_text("halo dari toko")
    env.panel_site = True

    def get(host):
        url = f"https://{host}.lab:{ports[1]}/"
        r = subprocess.run(
            [
                "/usr/bin/curl",
                "-sk",
                "--noproxy",
                "*",
                "--retry",
                "5",
                "--retry-connrefused",
                "--retry-delay",
                "1",
                "-m",
                "5",
                "--resolve",
                f"{host}.lab:{ports[1]}:127.0.0.1",
                "-w",
                "%{http_code}",
                url,
            ],
            capture_output=True,
            text=True,
        )
        return r.stdout[-3:], r.stdout[:-3]

    class Real(Rec):
        def run(self, argv, sudo=False):
            super().run(argv, sudo)
            return subprocess.run(argv).returncode if argv[0] == str(ng) else 0

    def nginx(*a):
        assert subprocess.run([str(ng), *a]).returncode == 0

    nginx()
    try:
        add("toko", env.mp / "wwwroot/site1/public")
        add("panel", "9")
        for _ in range(50):  # the reload finishes in the background
            if get("panel")[0] == "502":
                break
            time.sleep(0.1)
        assert get("toko") == ("200", "halo dari toko") and get("panel")[0] == "502"
        assert U.execute(env, U.build_plan(env, 1), Real(), io.StringIO()) == 0
        for again in (False, True):
            if again:  # like a restart of nginx or the Mac: a full stop, then a start from Homebrew's nginx.conf
                nginx("-s", "stop")
                for _ in range(50):
                    if not (tmp_path / "nginx.pid").exists():
                        break
                    time.sleep(0.1)
                nginx()
            assert get("toko") == ("200", "halo dari toko")
            for _ in range(50):  # the reload finishes in the background
                if get("panel")[0] == "000":
                    break
                time.sleep(0.1)
            assert get("panel")[0] == "000", "the panel site must be gone, not a 502"
    finally:
        subprocess.run([str(ng), "-s", "stop"])


def test_execute_level3_full_with_verified_backup(tmp_path):
    env = make_env(tmp_path)
    rec = Rec()
    dest = tmp_path / "out"
    with open(tmp_path / "log.txt", "w") as f:
        rc = U.execute(env, U.build_plan(env, 3, str(dest)), rec, f, lab_backup=fresh_dump(env))
    assert rc == 0, open(tmp_path / "log.txt").read()
    assert not env.mp.exists() and not (env.home / ".config/macminiops").exists() and not (env.brew / "var/mysql").exists()
    assert not (env.brew / "bin/lab").is_symlink() and not (tmp_path / "caroot").exists()
    assert (env.home / "pribadi.txt").read_text() == "jangan hapus"
    assert (env.home / "Library/LaunchAgents/com.macminiops.hermes-dashboard.plist").exists()
    bk = next(dest.glob("macpanel-final-*"))
    assert U.verify_backup(bk) >= 6
    with tarfile.open(bk / "wwwroot.tar.gz") as t:
        names = t.getnames()
    assert any(n.endswith("index.php") for n in names) and not any("node_modules" in n for n in names)
    assert len(list(bk.glob("backup/staging/*/mysql-all.sql.gz"))) == 1
    assert oct(os.stat(bk).st_mode & 0o777) == "0o700" and oct(os.stat(bk / "config.tar.gz").st_mode & 0o777) == "0o600"
    assert any(r for r, a in rec.calls), "there must be a root step that goes through sudo"
    for r, a in rec.calls:
        if a and a[0].startswith(str(env.brew)) and "uninstall" in a:
            assert not r, "brew uninstall must run as a normal user"


def test_backup_without_fresh_dump_aborts_and_deletes_nothing(tmp_path):
    env = make_env(tmp_path)
    with open(tmp_path / "log.txt", "w") as f:
        rc = U.execute(env, U.build_plan(env, 3, str(tmp_path / "out")), Rec(), f, lab_backup=lambda: True)
    assert rc == 1 and "GAGAL" in open(tmp_path / "log.txt").read()
    assert env.mp.exists() and (env.brew / "var/mysql/data").exists() and (env.home / ".config/macminiops/db.env").exists()


def test_backup_lab_failure_aborts(tmp_path):
    env = make_env(tmp_path)

    def boom():
        raise U.UninstallError("macpanel backup gagal")

    with open(tmp_path / "log.txt", "w") as f:
        assert U.execute(env, U.build_plan(env, 3, str(tmp_path / "out")), Rec(), f, lab_backup=boom) == 1
    assert env.mp.exists()


def test_not_enough_space_aborts(tmp_path, monkeypatch):
    env = make_env(tmp_path)
    monkeypatch.setattr(U.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=1000, total=1, used=1))
    with open(tmp_path / "log.txt", "w") as f:
        assert U.execute(env, U.build_plan(env, 3, str(tmp_path / "out")), Rec(), f, lab_backup=fresh_dump(env)) == 1
    assert "ruang kosong" in open(tmp_path / "log.txt").read() and env.mp.exists()


def test_verify_detects_tamper_and_truncation(tmp_path):
    env = make_env(tmp_path)
    out = U.make_backup(env, tmp_path / "o", fresh_dump(env))
    U.verify_backup(out)
    f = out / "notes.tar.gz"
    data = f.read_bytes()
    f.write_bytes(data[:-10])
    with pytest.raises(U.UninstallError):
        U.verify_backup(out)
    f.write_bytes(data)
    U.verify_backup(out)
    next(out.glob("backup/staging/*/mysql-all.sql.gz")).write_bytes(b"lain")
    with pytest.raises(U.UninstallError, match="verifikasi"):
        U.verify_backup(out)
    (out / "MANIFEST.json").unlink()
    with pytest.raises(U.UninstallError):
        U.verify_backup(out)


def test_failed_required_step_stops(tmp_path):
    env = make_env(tmp_path)
    plan = U.build_plan(env, 2)
    next(s for s in plan if s["desc"] == "hentikan daemon blokir port")["tolerate"] = False
    rec = Rec(fail_on="pf-block")
    assert U.execute(env, plan, rec, open(tmp_path / "l", "w")) == 1
    assert not [a for _, a in rec.calls if a[0] == "/sbin/pfctl"]


def args(**kw):
    d = dict(with_docker_tools=False, level=1, backup_dir="", apply=False, yes=False, confirm_host="")
    d.update(kw)
    return types.SimpleNamespace(**d)


def test_cmd_plan_only_changes_nothing(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path)
    monkeypatch.setattr(U, "detect", lambda: env)
    assert U.uninstall_cmd(args(level=3, backup_dir=str(tmp_path / "o"))) == 0
    assert "HANYA RENCANA" in capsys.readouterr().out and env.mp.exists()


def test_cmd_apply_requires_confirmation(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path)
    monkeypatch.setattr(U, "detect", lambda: env)
    monkeypatch.setattr(U, "execute", lambda *a, **k: 99)  # never run it for real in a test
    monkeypatch.setattr(U.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=1))
    monkeypatch.setattr(U.sys.stdin, "isatty", lambda: False)
    assert U.uninstall_cmd(args(level=1, apply=True)) == 1
    assert U.uninstall_cmd(args(level=3, backup_dir=str(tmp_path / "o"), apply=True, yes=True)) == 1, "--yes must not skip the level 3 confirmation"
    assert U.uninstall_cmd(args(level=3, backup_dir=str(tmp_path / "o"), apply=True, confirm_host="salah")) == 1
    monkeypatch.setattr(U.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=0))
    assert U.uninstall_cmd(args(level=3, backup_dir=str(tmp_path / "o"), apply=True, confirm_host=U.hostname())) == 99, "right machine name: should go ahead"
    assert U.uninstall_cmd(args(level=3, backup_dir=str(tmp_path / "o"), apply=True, confirm_host="salah")) == 1
    assert env.mp.exists() and (env.home / "Library/LaunchAgents/com.macminiops.panel.plist").exists()


def test_cmd_refuses_missing_or_foreign_mp(tmp_path, monkeypatch):
    env = make_env(tmp_path)
    monkeypatch.setattr(U, "detect", lambda: env)
    os.rmdir(env.mp / "server/scripts") if not any((env.mp / "server/scripts").iterdir()) else None
    import shutil

    shutil.rmtree(env.mp / "server")
    assert U.uninstall_cmd(args()) == 1
    env.mp = tmp_path / "nonexistent"
    assert U.uninstall_cmd(args()) == 1


def test_backup_verification_failure_aborts_before_any_delete(tmp_path, monkeypatch):
    env = make_env(tmp_path)

    def bad(out):
        raise U.UninstallError("verifikasi gagal (simulasi)")

    monkeypatch.setattr(U, "verify_backup", bad)
    with open(tmp_path / "log.txt", "w") as f:
        assert U.execute(env, U.build_plan(env, 3, str(tmp_path / "out")), Rec(), f, lab_backup=fresh_dump(env)) == 1
    assert env.mp.exists() and (env.brew / "var/mysql/data").exists()


@pytest.mark.macos
def test_exit_code_reflects_failure(tmp_path):
    import subprocess as sp
    import sys

    (tmp_path / "MacPanel/server").mkdir(parents=True)
    env = {**os.environ, "HOME": str(tmp_path), "MACPANEL_HOME": str(tmp_path / "MacPanel")}
    lab = os.path.join(os.path.dirname(__file__), "..", "macpanel")
    r = sp.run([sys.executable, lab, "uninstall", "--level", "3"], capture_output=True, text=True, env=env)
    assert r.returncode == 1 and "wajib" in r.stderr


def test_docker_tools_optional_not_in_default_level3(tmp_path):
    env = make_env(tmp_path)
    env.formulas |= {"colima", "docker", "lima", "docker-compose"}
    default = " ".join(s["desc"] for s in U.build_plan(env, 3, str(tmp_path / "o")))
    assert "brew uninstall nginx" in default and not any(f"brew uninstall {f}" in default for f in ("colima", "docker", "lima", "docker-compose"))
    withd = " ".join(s["desc"] for s in U.build_plan(env, 3, str(tmp_path / "o"), with_docker=True))
    assert all(f"brew uninstall {f}" in withd for f in ("colima", "docker", "lima", "docker-compose"))


def test_final_backup_cannot_be_inside_what_is_deleted_even_through_a_link(tmp_path):
    """The old check compared path text: a link (or upper/lower case on APFS) to ~/MacPanel passed, and the backup was then deleted along with it."""
    env = make_env(tmp_path)
    (tmp_path / "disk").symlink_to(env.mp / "backup")
    bad = [tmp_path / "disk/akhir", env.brew / "var/mysql/akhir", env.home / ".cache/macpanel/akhir"]
    if (env.home / "macpanel").exists():  # the disk does not distinguish upper and lower case
        bad.append(env.home / "macpanel/akhir")
    for d in bad:
        with pytest.raises(U.UninstallError, match="backup-dir"):
            U.build_plan(env, 3, backup_dir=str(d))
    assert U.build_plan(env, 3, backup_dir=str(tmp_path / "aman"))


def test_the_full_warp_tunnel_is_returned_before_its_guard_is_removed():
    from labcli import uninstall as U

    assert "com.macminiops.warp-full" in U.PANEL_AGENTS and "com.macminiops.warp-full" in U.NET_AGENTS


def test_a_mac_without_docker_is_not_asked_to_stop_it(tmp_path):
    """It happened on a clean Mac: Docker was never installed, and the removal stopped halfway because `colima` did not exist."""
    env = make_env(tmp_path)
    asks = lambda: any(s.get("argv", [""])[0].endswith("bin/colima") for s in U.build_plan(env, 2))
    assert asks()
    env.formulas -= {"colima"}
    assert not asks()


def test_a_missing_program_is_an_exit_code_not_a_crash(tmp_path):
    """A step that may fail may still fail when its program is already gone; a required step still stops the removal."""
    env, gone = make_env(tmp_path), str(tmp_path / "tidak-ada")
    assert U.Runner().run([gone]) == 127
    after = env.home / "Library/Logs/panel.log"
    after.parent.mkdir(parents=True, exist_ok=True)
    after.write_text("x")
    real = types.SimpleNamespace(run=U.Runner().run, net_problems=lambda stops_dns: [], fw_pending=lambda: False, tun_present=lambda: False)
    plan = [U.step(2, "L2 aplikasi", "exec", "hentikan contoh", argv=[gone]), U.step(2, "L2 aplikasi", "rm", "hapus contoh", path=str(after))]
    with_tolerance = [{**plan[0], "tolerate": True}, plan[1]]
    U.execute(env, plan, real, io.StringIO())
    assert after.exists()
    U.execute(env, with_tolerance, real, io.StringIO())
    assert not after.exists()
