"""`macpanel public emergency`: what stops, what stays stopped, and what comes back. The tunnel processes are the real ones, behind a launchd and a cloudflared of a few
lines (pubbox.py); the maintenance page is that of a real nginx (skipped where nginx is not installed)."""

import http.client
import json
import os
import signal
import subprocess
import time
from types import SimpleNamespace

import pytest
from labcli import emergency, nginx, pages, public, setup, sitepages, waf
from pubbox import Box, alive, lc
from test_public_https import HTTP, HTTPS, LOCKED, free, lab, real
from test_public_https import box as web  # noqa: F401 - fixture

ANSWER = emergency.answer  # before conftest.py replaces it
FIXED, TEMP = "com.macminiops.public-domain", "com.macminiops.public."


@pytest.fixture
def box(tmp_path, monkeypatch):
    b = Box(tmp_path, monkeypatch.setattr, temporary=True)
    (b.root / "nginx.conf").write_text(f"http {{\n    include {b.root}/nginx/sites/*.conf;\n}}\n")
    b.loads, b.refuses = [], ""

    def reload():
        b.loads.append((time.time(), pages.URGENT in (waf.DIR / "http.conf").read_text()))
        return ""

    monkeypatch.setattr(nginx, "nginx_test", lambda: SimpleNamespace(returncode=int(bool(b.refuses)), stdout="", stderr=b.refuses))
    monkeypatch.setattr(nginx, "reload_error", reload)
    yield b
    b.close()


@pytest.fixture
def one(box, capsys):
    """A fixed address (toko), the webhook, and temporary ones without (blog) and with a limit (api)."""
    box.connect(capsys)
    for argv in (["fixed", "toko", "--host", "toko"], ["hook", "on"], ["on", "blog", "--ttl", "0"], ["on", "api", "--ttl", "60"]):
        rc, out = box.lab(capsys, *argv)
        assert rc == 0, out
    assert running(box) == {FIXED, TEMP + "blog", TEMP + "api"} and len(flared(box)) == 3
    return box


def running(box):
    """The labels of tunnels that launchd has, whether or not their process lives. The login at Cloudflare is no tunnel."""
    return {f.stem for f in (box.root / "launchd").glob("*.pid")} - {box.D.LOGIN_LABEL}


def flared(box):
    """The cloudflareds that are alive, as the numbers of their processes."""
    f = box.root / "calls.jsonl"
    return [d["pid"] for d in map(json.loads, f.read_text().splitlines()) if ("run" in d or "temp" in d) and alive(d["pid"]) and "defunct" not in ps(d["pid"])]


def ps(pid):
    return subprocess.run(["/bin/ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout


def info(box, capsys):
    rc, out = box.lab(capsys, "emergency", "status", "--json")
    assert rc == 0, out
    return json.loads(out)


def closed(box):
    """No tunnel, nothing that launchd would start after a restart, and the page at every address."""
    return not running(box) and not flared(box) and not list(box.T.AGENTS.glob("*.plist")) and box.D.cut() and pages.URGENT in (waf.DIR / "http.conf").read_text()


# ---------------------------------------------------------------- closing and opening


def test_cut_stops_every_tunnel_and_off_brings_back_what_has_no_limit(one, capsys):
    records, calls, before = [dict(r) for r in one.api.records], len(one.api.calls), one.ingress()
    old, begin = one.P.read_state("blog")["url"], time.time()
    rc, out = one.lab(capsys, "emergency", "cut")
    assert rc == 0 and "OK: semua alamat publik diputus, termasuk alamat webhook" in out and "api tidak dibuka lagi" in out, out
    assert closed(one)
    stops = [d["at"] for d in map(json.loads, (one.root / "calls.jsonl").read_text().splitlines()) if ("stop" in d or "temp_stop" in d) and d["at"] > begin]
    assert len(stops) == 3 and one.loads[-1][1] and [t for t, page in one.loads if page][0] < min(stops), "the page is there before the first tunnel stops"
    d = info(one, capsys)
    assert d.pop("at") > time.time() - 60 and d == {
        "level": "cut",
        "open": [{"site": "blog", "url": "", "kind": "temp", "forever": True}, {"site": "toko", "url": "https://toko.contoh.com", "kind": "fixed", "forever": True}],
        "lost": ["api"],
        "hook": True,
    }
    assert json.loads(one.lab(capsys, "status", "--json")[1])["urgent"]["level"] == "cut"

    rc, out = one.lab(capsys, "emergency", "off")
    assert rc == 0, out
    assert "OK: toko tersambung lagi di https://toko.contoh.com" in out and "https://hook.contoh.com/hook/" in out and "PERINGATAN: api tidak dibuka lagi" in out
    new = one.P.read_state("blog")["url"]
    assert new != old and f"OK: blog tersambung lagi di {new}" in out
    assert running(one) == {FIXED, TEMP + "blog"} and one.ingress() == before and one.info()["hosts"][0]["ready"]
    assert one.api.records == records and not [c for c in one.api.calls[calls:] if not c.startswith("DNS ")], "no DNS record was touched, and Cloudflare not even asked"
    assert info(one, capsys) | {"open": []} == {"level": "", "at": 0, "open": [], "lost": [], "hook": True}
    assert not one.loads[-1][1] and not one.P.conf_path("api").exists() and one.P.read_state("api") is None
    assert "tidak menyala" in one.lab(capsys, "emergency", "off")[1]


def test_maintenance_leaves_the_tunnels_and_the_settings_of_the_sites_alone(one, capsys):
    sitepages.maintenance(SimpleNamespace(site="blog", state="on", note="Kembali pukul 10.00", note_stdin=False))
    pages_before, pids = waf.load()["pages"], flared(one)
    states = {n: one.P.read_state(n) for n in ("toko", "blog", "api")}
    rc, out = one.lab(capsys, "emergency", "maint")
    assert rc == 0 and "halaman perawatan" in out
    d = info(one, capsys)
    assert d["level"] == "maint" and [r["site"] for r in d["open"]] == ["api", "blog", "toko"] and d["lost"] == [] and d["open"][0]["forever"] is False
    since = d["at"]
    assert one.lab(capsys, "emergency", "maint")[0] == 0 and info(one, capsys)["at"] == since, "pressed twice"
    rc, out = one.lab(capsys, "off", "api")
    rc, out = one.lab(capsys, "on", "api", "--ttl", "60")
    assert rc == 0 and "pengunjung melihat halaman perawatan" in out, "opening is still possible, and says what visitors see"
    assert one.lab(capsys, "emergency", "off")[0] == 0
    assert waf.load()["pages"] == pages_before and flared(one)[:2] == pids[:2] and {n: one.P.read_state(n) for n in ("toko", "blog")} == {n: states[n] for n in ("toko", "blog")}
    assert one.D.noted() is None and waf.load()["urgent"] == {"level": "", "at": 0}


def test_from_cut_to_maintenance_is_never_open_in_between(one, capsys):
    one.lab(capsys, "emergency", "cut")
    n = len(one.loads)
    rc, out = one.lab(capsys, "emergency", "maint")
    assert rc == 0 and "toko tersambung lagi" in out and "api tidak dibuka lagi" in out, out
    assert len(flared(one)) == 2 and all(page for _, page in one.loads[n:]) and info(one, capsys)["level"] == "maint"


def test_cut_again_keeps_the_time_and_the_lost_sites(one, capsys):
    one.lab(capsys, "emergency", "maint")
    one.lab(capsys, "emergency", "cut")
    first = info(one, capsys)
    time.sleep(1.1)
    assert one.lab(capsys, "emergency", "cut")[0] == 0 and info(one, capsys) == first and first["lost"] == ["api"]


def test_cut_without_any_open_site_keeps_the_next_one_closed(box, capsys):
    assert box.lab(capsys, "emergency", "cut")[0] == 0
    rc, out = box.lab(capsys, "on", "toko")
    assert rc == 1 and "macpanel public emergency off" in out and box.P.names_active() == []


# ---------------------------------------------------------------- it stays closed


def restart_the_mac(box):
    """Everything is killed at once. At login launchd loads what is in LaunchAgents."""
    for f in (box.root / "launchd").glob("*.pid"):
        for pid in (*flared(box), int(f.read_text())):
            if alive(pid):
                os.kill(pid, signal.SIGKILL)
        f.unlink(missing_ok=True)
    for p in box.T.AGENTS.glob("*.plist"):
        lc(box.root, "bootstrap", "gui/0", str(p))


def upgrade(monkeypatch, box):
    for k in ("panel_site", "jobs_via_panel", "refresh_panel_jobs", "link_command"):
        monkeypatch.setattr(setup, k, lambda: None)
    monkeypatch.setattr(setup, "LAUNCH", box.T.AGENTS)
    monkeypatch.setattr(setup.menubar, "refresh", lambda: "")
    monkeypatch.setattr(setup.backup, "BK_PLIST", box.root / "none")
    setup.upgrade()


@pytest.mark.parametrize("what", ["resume", "upgrade", "restart", "nginx reload", "waf", "site"])
def test_it_stays_disconnected(one, capsys, monkeypatch, what):
    one.lab(capsys, "emergency", "cut")
    started = len(one.calls())
    if what == "upgrade":  # also what an update of the panel does
        upgrade(monkeypatch, one)
    elif what == "restart":
        restart_the_mac(one)
    elif what == "nginx reload":
        monkeypatch.setattr(nginx, "sh", lambda cmd: SimpleNamespace(returncode=0, stdout="", stderr=""))
        nginx.nginx(SimpleNamespace(act="reload"))
    elif what == "waf":
        waf.set_ip(SimpleNamespace(what="block", ip="203.0.113.7", note="", site=None))
    elif what == "site":  # closing one address, pausing another site, a reload that closes a third one
        assert one.lab(capsys, "off", "toko")[0] == 0 and one.lab(capsys, "hook", "off")[0] == 0
        (one.root / "sites/blog.conf").unlink()
        one.P.sync()
    for _ in range(2):  # the panel does this every five minutes
        assert one.lab(capsys, "resume")[0] == 0
    time.sleep(0.6)
    assert closed(one) and len(one.calls()) == started, "no cloudflared was started, not even for a moment"


@pytest.mark.parametrize("record", ["both", "guard.json"])
def test_a_process_that_launchd_starts_all_the_same_goes_away(one, capsys, record):
    """KeepAlive, or a Mac that lost its power between the page and the end of the tunnels: the definition of the job is still there. One record of the mode is enough."""
    fixed, temp = one.T.plist().read_bytes(), (one.P.PUBLIC_DIR / "blog.plist").read_bytes()
    one.lab(capsys, "emergency", "cut")
    if record == "guard.json":
        (one.P.PUBLIC_DIR / "emergency").unlink()
    started = len(one.calls())
    one.T.plist().write_bytes(fixed)
    (one.root / "blog.plist").write_bytes(temp)
    one.D.lc("bootstrap", "gui/0", str(one.T.plist()))
    one.D.lc("bootstrap", "gui/0", str(one.root / "blog.plist"))
    assert one.until(lambda: FIXED not in running(one) and not one.T.plist().exists()), "with KeepAlive it has to take itself out of launchd"
    assert one.until(lambda: not alive(int((one.root / f"launchd/{TEMP}blog.pid").read_text())))
    assert len(one.calls()) == started and one.P.forever(one.P.read_state("blog")), "nothing was started, and blog still comes back later"
    one.lab(capsys, "resume")
    assert closed(one)


def test_resume_stops_what_runs_all_the_same(one, capsys):
    """The mode was set in guard.json only, for instance because the power went away in the middle of the command."""
    waf.DIR.mkdir(parents=True, exist_ok=True)
    waf.STATE.write_text(json.dumps(waf.load() | {"urgent": {"level": "cut", "at": 5}}))
    assert one.D.noted() is None and len(flared(one)) == 3
    rc, out = one.lab(capsys, "resume")
    assert "sudah dihentikan lagi" in out and not running(one) and not flared(one)
    assert info(one, capsys)["lost"] == ["api"] and one.D.noted()["level"] == "cut"


def test_the_tunnels_stop_by_themselves_when_launchd_does_not_answer(one):
    one.D.note_level("cut", 1)
    assert one.until(lambda: not flared(one), 15)


def test_the_job_of_the_fixed_addresses_cannot_be_started(one, capsys):
    """Below every command: whatever calls this in a later version."""
    one.lab(capsys, "emergency", "cut")
    assert "sedang diputus" in one.T.start() and closed(one)


@pytest.mark.parametrize("argv", [["on", "api"], ["on", "blog", "--ttl", "0"], ["fixed", "api", "--host", "api"], ["hook", "on"]], ids=" ".join)
def test_nothing_can_be_opened_and_the_way_out_is_named(one, capsys, argv):
    one.lab(capsys, "emergency", "cut")
    records, states = list(one.api.records), {n: one.P.read_state(n) for n in one.P.names_active()}
    rc, out = one.lab(capsys, *argv)
    assert rc == 1 and "sedang diputus" in out and "macpanel public emergency off" in out
    assert closed(one) and one.api.records == records and {n: one.P.read_state(n) for n in one.P.names_active()} == states


def test_a_new_login_at_cloudflare_starts_no_tunnel(one, capsys):
    one.lab(capsys, "emergency", "cut")
    (one.D.DIR / "cert.pem").unlink()
    assert one.info()["state"] == "broken"
    assert one.lab(capsys, "domain", "login")[0] == 0
    one.approve()
    assert one.until(lambda: one.info()["state"] == "ready")
    assert one.until(lambda: not one.D.running(one.D.LOGIN_LABEL)) and not flared(one) and not one.T.plist().exists()
    one.lab(capsys, "emergency", "off")
    assert one.info()["hosts"][0]["ready"]


# ---------------------------------------------------------------- damage


@pytest.mark.parametrize("text", ["{", "[]", "", '{"urgent": 7}', '{"urgent": {"level": "off"}}', '{"urgent": {"level": ["cut"]}}', '{"urgent": {}}', '{"urgent": {"level": ""}}', None], ids=str)
@pytest.mark.parametrize("level", ["maint", "cut"])
def test_a_damaged_settings_file_opens_nothing(one, capsys, text, level):
    one.lab(capsys, "emergency", level)
    waf.STATE.unlink() if text is None else waf.STATE.write_text(text)
    assert waf.load()["urgent"]["level"] == level and one.D.emergency()["level"] == level
    waf.set_ip(SimpleNamespace(what="block", ip="203.0.113.7", note="", site=None))  # any change writes the file and the page anew
    assert json.loads(waf.STATE.read_text())["urgent"]["level"] == level and pages.URGENT in (waf.DIR / "http.conf").read_text()
    one.lab(capsys, "resume")
    assert bool(flared(one)) == (level == "maint")
    assert one.lab(capsys, "emergency", "off")[0] == 0 and one.D.emergency()["level"] == ""


@pytest.mark.parametrize("text", ["{", "", "[]", '{"level": "x"}', '{"level": ""}', None], ids=str)
def test_a_damaged_second_record_opens_nothing(one, capsys, text):
    one.lab(capsys, "emergency", "cut")
    f = one.P.PUBLIC_DIR / "emergency"
    assert f.stat().st_mode & 0o777 == 0o600
    f.unlink() if text is None else f.write_text(text)
    assert one.D.cut() and waf.load()["urgent"]["level"] == "cut"
    one.lab(capsys, "resume")
    assert closed(one)


def test_a_part_that_cannot_be_read_without_a_second_record_counts_as_cut(box):
    waf.DIR.mkdir(parents=True)
    for text, level in (('{"urgent": "x"}', "cut"), ('{"urgent": {"level": "maint", "at": "x"}}', "maint"), ("{", ""), ("{}", ""), ('{"urgent": {"level": "", "at": 0}}', "")):
        waf.STATE.write_text(text)
        assert (box.D.emergency()["level"], waf.load()["urgent"]["level"]) == (level, level), text
    waf.STATE.unlink()
    assert box.D.emergency() == {"level": "", "at": 0} and not box.D.told_to_stop()
    box.P.PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    for text in ("{", "", "[]", '{"level": "x"}'):  # the second record is there and says nothing: it only exists while the mode is on
        (box.P.PUBLIC_DIR / "emergency").write_text(text)
        assert box.D.cut() and box.D.told_to_stop() and waf.load()["urgent"]["level"] == "cut", text


# ---------------------------------------------------------------- when something fails


def test_a_cloudflared_without_its_job_is_stopped_too(one, capsys):
    pid = int((one.root / f"launchd/{TEMP}blog.pid").read_text())
    orphan = one.P.read_state("blog")["pid"]
    os.kill(pid, signal.SIGKILL)
    assert one.until(lambda: not alive(pid)) and alive(orphan)
    rc, out = one.lab(capsys, "emergency", "cut")
    assert rc == 0 and closed(one), out


def test_a_process_that_does_not_stop_is_named_and_the_rest_is_cut(one, capsys, monkeypatch):
    one.ctl(deaf=True)
    one.lab(capsys, "off", "blog")
    one.lab(capsys, "on", "blog", "--ttl", "0")
    os.kill(int((one.root / f"launchd/{TEMP}blog.pid").read_text()), signal.SIGKILL)
    kill, stubborn = os.kill, one.P.read_state("blog")["pid"]
    with monkeypatch.context() as m:
        m.setattr(public, "FELLED", 3)
        m.setattr(public.os, "kill", lambda pid, sig: None if pid == stubborn else kill(pid, sig))
        rc, out = one.lab(capsys, "emergency", "cut")
    assert rc == 1 and "belum berhenti: blog. Yang lain sudah diputus" in out and "OK: semua" not in out, out
    assert one.D.cut() and flared(one) == [stubborn]
    assert one.lab(capsys, "emergency", "cut")[0] == 0 and closed(one)


def test_a_job_that_launchd_keeps_is_named(one, capsys):
    (one.root / f"launchd/stuck-{FIXED}").touch()
    rc, out = one.lab(capsys, "emergency", "cut")
    assert rc == 1 and "belum berhenti: toko" in out and not flared(one)


def test_a_process_of_somebody_else_is_never_touched(one, capsys, monkeypatch):
    """The owner can have a tunnel of his own, and a number in an old state can belong to another program by now."""
    now = one.P.processes()
    foreign = {900001: (1, "/opt/homebrew/bin/cloudflared tunnel run punya-sendiri"), 900002: (1, "/opt/homebrew/bin/cloudflared tunnel --url http://127.0.0.1:3000")}
    one.P.update_state("blog", pid=900002)
    monkeypatch.setattr(public, "processes", lambda: now | foreign)
    found = {pid for pid, _ in one.P.carriers(one.P.jobs())}
    assert not found & {*foreign} and {*flared(one)} <= found


def test_cut_goes_on_when_nginx_refuses(one, capsys):
    one.refuses = "[emerg] boom"
    rc, out = one.lab(capsys, "emergency", "cut")
    assert rc == 0 and "PERINGATAN: halaman perawatan tidak bisa dipasang" in out and "boom" in out
    assert not running(one) and not flared(one) and one.D.cut()
    one.lab(capsys, "resume")
    assert not flared(one)
    assert one.lab(capsys, "emergency", "off")[0] == 0 and len(flared(one)) == 2, "the page was never there, so nothing keeps the sites closed"


def test_maintenance_that_nginx_refuses_changes_nothing_and_says_what_to_do(one, capsys):
    before, one.refuses = waf.load(), "[emerg] boom"
    rc, out = one.lab(capsys, "emergency", "maint")
    assert rc == 1 and "boom" in out and "macpanel public emergency cut" in out and waf.load() == before and one.D.noted() is None


def test_off_that_nginx_refuses_opens_nothing(one, capsys):
    one.lab(capsys, "emergency", "cut")
    one.refuses = "[emerg] boom"
    rc, out = one.lab(capsys, "emergency", "off")
    assert rc == 1 and "tetap menyala" in out and closed(one) and info(one, capsys)["lost"] == ["api"]


def test_with_an_nginx_conf_of_ones_own_the_tunnels_still_stop_and_come_back(one, capsys):
    (one.root / "nginx.conf").write_text("http {\n    include sites/*.conf;\n}\n")
    for f in waf.DIR.glob("*.conf"):
        f.unlink()
    waf.STATE.unlink(missing_ok=True)
    assert one.lab(capsys, "emergency", "cut")[0] == 0 and not flared(one)
    assert one.lab(capsys, "emergency", "off")[0] == 0 and len(flared(one)) == 2


@pytest.mark.parametrize("label, gone, back", [(TEMP + "blog", ["blog"], "toko"), (FIXED, ["toko", "webhook"], "blog")], ids=["temporary", "fixed"])
def test_one_address_that_fails_does_not_keep_the_others_closed(one, capsys, label, gone, back):
    one.lab(capsys, "emergency", "cut")
    (one.root / f"launchd/refuse-{label}").touch()
    rc, out = one.lab(capsys, "emergency", "off")
    assert rc == 1 and f"belum kembali: {', '.join(gone)}" in out and f"OK: {back} tersambung lagi" in out and all(f"PERINGATAN: {n} belum kembali: Bootstrap failed" in out for n in gone), out
    assert one.D.emergency()["level"] == ""
    (one.root / f"launchd/refuse-{label}").unlink()
    one.lab(capsys, "resume")
    assert running(one) == {FIXED, TEMP + "blog"}, "the panel tries again by itself"


def test_a_command_that_is_told_to_stop_finishes_the_cut(one, capsys, monkeypatch):
    halt = public.halt

    def stopped():
        os.kill(os.getpid(), signal.SIGTERM)
        return halt()

    monkeypatch.setattr(public, "halt", stopped)
    assert one.lab(capsys, "emergency", "cut")[0] == 0 and closed(one)


def test_a_waf_command_that_hangs_does_not_keep_the_sites_open(one, capsys, monkeypatch):
    monkeypatch.setattr(emergency, "LOCK_S", 0.3)
    with waf.locked():
        t0 = time.time()
        rc, out = one.lab(capsys, "emergency", "maint")
        assert rc == 1 and "belum selesai" in out and time.time() - t0 < 5
        rc, out = one.lab(capsys, "emergency", "cut")
    assert rc == 0 and "perintah WAF lain belum selesai" in out and not flared(one) and one.D.cut()


# ---------------------------------------------------------------- a real nginx


@real
def test_every_public_address_shows_the_page_and_the_lan_side_does_not_change(web, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(emergency, "answer", ANSWER)
    web.site(LOCKED % web.dir)
    web.opened()
    inside = free()  # the same sites at home and over Tailscale; plain http here, because the certificate does not matter for this
    at = f"listen 127.0.0.1:{inside}; set_real_ip_from 127.0.0.1; real_ip_header CF-Connecting-IP; {public.GUARD_SERVER} location / {{ root {web.dir}/www; try_files /index.html =404; }}"
    (web.dir / "sites/lab.conf").write_text("".join(f"server {{ server_name {n}.lab; {at} }}\n" for n in ("toko", "blog", "public")))

    def at_home(name, ip):
        c = http.client.HTTPConnection("127.0.0.1", inside, timeout=5)
        c.request("GET", "/", headers={"Host": f"{name}.lab", "CF-Connecting-IP": ip, "X-Forwarded-Host": "toko.public.invalid"})
        r = c.getresponse()
        r.read()
        c.close()
        return r.status

    waf.set_ip(SimpleNamespace(what="block", ip="203.0.113.0/24", note="", site=None))
    web.start()
    assert web.ask("/", headers=HTTPS)[0] == 401
    lab("emergency", "maint")
    for path, method, h in (("/", "GET", HTTPS), ("/", "GET", HTTP), ("/app", "POST", HTTPS), ("/index.html", "GET", {"CF-Connecting-IP": "100.64.0.9"}), ("/.macpanel-page/404", "GET", HTTPS)):
        assert web.ask(path, method, headers=h)[0] == 503, (path, h)
    assert web.ask("/", headers=HTTPS | {"CF-Connecting-IP": "203.0.113.5"})[0] == 403, "who is blocked stays blocked"
    assert web.seen == []
    for n in ("toko", "blog", "public"):
        for ip in ("100.64.0.9", "198.51.100.7"):  # the owner never gets a maintenance page, so somebody else has to look as well
            assert at_home(n, ip) == 200, f"{n}.lab stays open"
    web.site(name="blog")
    sitepages.maintenance(SimpleNamespace(site="blog", state="on", note="", note_stdin=False))
    assert [at_home(n, "198.51.100.7") for n in ("toko", "blog")] == [200, 503], "the maintenance of one site does show there"
    lab("emergency", "off")
    assert at_home("blog", "198.51.100.7") == 503 and at_home("toko", "198.51.100.7") == 200
    assert web.ask("/", headers=HTTPS)[0] == 401 and web.ask("/", headers=HTTP)[0] == 307
    assert "halaman perawatan" in capsys.readouterr().out


@real
def test_a_listener_that_keeps_showing_the_site_is_found(web, monkeypatch, capsys):  # noqa: F811
    """`nginx -s reload` also succeeds when the running nginx cannot take the new configuration and goes on with the old one."""
    monkeypatch.setattr(emergency, "answer", ANSWER)
    monkeypatch.setattr(emergency, "SHOWN_S", 0.5)
    web.opened()
    web.start()
    monkeypatch.setattr(nginx, "reload_error", lambda: "")
    with pytest.raises(SystemExit):
        lab("emergency", "maint")
    assert "belum tampil di toko" in capsys.readouterr().err
    assert ANSWER(1) is None
