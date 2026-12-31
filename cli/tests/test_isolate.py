"""`macpanel isolate` end to end: the real commands, sandbox-exec, PHP-FPM, Python and git in a fake home (previewkit.py). launchd, nginx and mkcert are stand-ins."""

import fcntl
import json
import re
import socket
import tempfile

import pytest
from appkit import free
from previewkit import FPM, PHP, Kit, fcgi

pytestmark = [pytest.mark.macos, pytest.mark.skipif(not FPM.exists(), reason="needs PHP 8.4")]

INDEX = """<?php $h = '%(home)s';
$s = @fsockopen('127.0.0.1', %(port)d, $no, $why, 3);
echo json_encode(['situs' => getenv('MACPANEL_SITE') ?: '-', 'surat' => @file_get_contents("$h/Documents/surat.txt") !== false, 'lain' => @file_get_contents("$h/MacPanel/wwwroot/lain/.env") !== false,
  'tulis' => @file_put_contents("$h/Documents/baru.txt", 'x') !== false, 'sendiri' => @file_put_contents(__DIR__ . '/a.txt', 'x') !== false, 'port' => (bool) $s]);
"""
TASK = """import json, os
def ok(p):
    try: return bool(open(p).read())
    except OSError: return False
json.dump({'situs': os.environ.get('MACPANEL_SITE', '-'), 'surat': ok('%(home)s/Documents/surat.txt')}, open('hasil.json', 'w'))
"""
APP = """import json, os
from http.server import BaseHTTPRequestHandler, HTTPServer
%(first)s
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        try: open('%(home)s/Documents/surat.txt'); surat = True
        except OSError: surat = False
        self.send_response(200); self.end_headers()
        self.wfile.write(json.dumps({'situs': os.environ.get('MACPANEL_SITE', '-'), 'surat': surat}).encode())
    def log_message(self, *a): pass
HTTPServer(('127.0.0.1', %(port)d), H).serve_forever()
"""
FREE, BOXED = {"situs": "-", "surat": True}, {"situs": "toko", "surat": False}


@pytest.fixture
def kit():
    k = Kit(tempfile.mkdtemp(prefix="m"))
    (k.home / "Documents").mkdir()
    (k.home / "Documents/surat.txt").write_text("isi")
    (k.www / "lain").mkdir()
    (k.www / "lain/.env").write_text("rahasia")
    yield k
    k.close()


@pytest.fixture
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(20)
        yield s.getsockname()[1]


@pytest.fixture
def shop(kit, port):
    d = kit.www / "toko"
    (d / "public").mkdir(parents=True)
    (d / "public/index.php").write_text(INDEX % {"home": kit.home, "port": port})
    (d / "tugas.py").write_text(TASK % {"home": kit.home})
    kit.ok("site", "add", "toko", d / "public", "--php", PHP)
    kit.ok("job", "add", "bersih", "--dir", d, "--cmd", "/usr/bin/python3 tugas.py", "--every", "1h")
    kit.d, kit.port = d, port
    return kit


def page(kit):
    return json.loads(fcgi(kit.tmp / "s/toko" / f"php-fpm-dev-{PHP}.sock", kit.d / "public/index.php")[1])


def told(kit, name="toko"):
    kit.ok("isolate", "status", "--json", name)
    return json.loads(kit.out)["sites"][name]


def sock_of(kit):
    return re.search(r"fastcgi_pass unix:(\S+);", (kit.sites / "toko.conf").read_text())[1]


def job(kit):
    """What the schedule can do. The stand-in for launchd runs it as soon as it is loaded."""
    for _ in range(100):
        if (kit.d / "hasil.json").exists() and (text := (kit.d / "hasil.json").read_text()):
            return json.loads(text)
        kit.wait(0.1)
    raise AssertionError((kit.home / "Library/Logs/lab/bersih.log").read_text())


def agents(kit):
    return sorted(p.stem for p in (kit.home / "Library/LaunchAgents").glob("com.lab.*.plist"))


def definition(kit):
    return (kit.home / "Library/LaunchAgents/com.lab.job.bersih.plist").read_bytes()


# ---------------------------------------------------------------- on and off


def test_a_php_site_and_its_schedule_move_into_the_box_and_out_again(shop):
    assert job(shop) == FREE and told(shop)["state"] == "off"
    before = agents(shop), definition(shop)
    (shop.d / "hasil.json").unlink()
    assert "OK: toko terisolasi" in shop.ok("isolate", "on", "toko")
    assert page(shop) == {"situs": "toko", "surat": False, "lain": False, "tulis": False, "sendiri": True, "port": False}
    assert job(shop) == BOXED and told(shop)["state"] == "on" and sock_of(shop) == str(shop.tmp / f"s/toko/php-fpm-dev-{PHP}.sock")
    assert "sudah terisolasi" in shop.ok("isolate", "on", "toko")

    (shop.d / "hasil.json").unlink()
    shop.ok("isolate", "off", "toko")
    assert job(shop) == FREE and told(shop)["state"] == "off" and sock_of(shop) == str(shop.tmp / f"r/php-fpm-dev-{PHP}.sock")
    assert (agents(shop), definition(shop)) == before and not list((shop.tmp / "s/toko").glob("*.sock"))


def test_a_site_with_an_app_of_its_own(kit):
    port, d = free(), kit.www / "toko"
    d.mkdir()
    (d / "app.py").write_text(APP % {"home": kit.home, "port": port, "first": ""})
    kit.ok("worker", "add", "toko", "--dir", d, "--cmd", "/usr/bin/python3 app.py")
    kit.ok("site", "add", "toko", port)
    assert kit.get(port) == FREE
    kit.ok("isolate", "on", "toko")
    assert kit.get(port) == BOXED and told(kit)["state"] == "on"
    kit.ok("isolate", "off", "toko")
    assert kit.get(port) == FREE


def test_a_site_that_cannot_work_in_the_box_goes_on_as_it_was(kit):
    port, d = free(), kit.www / "toko"
    d.mkdir()
    (d / "app.py").write_text(APP % {"home": kit.home, "port": port, "first": f"open('{kit.home}/Documents/surat.txt')"})
    kit.ok("worker", "add", "toko", "--dir", d, "--cmd", "/usr/bin/python3 app.py")
    kit.ok("site", "add", "toko", port)
    out = kit.bad("isolate", "on", "toko")
    assert "toko belum bisa diisolasi" in out and "berjalan seperti semula" in out
    assert "PermissionError" in out and kit.get(port) == FREE and told(kit)["state"] == "off" and "toko" not in (kit.ops / "isolate/isolate.json").read_text()


def test_a_site_that_does_not_come_back_either_is_told(kit):
    """What the app needs at its start is gone since it was started. Nobody may read then that it runs as before."""
    port, d, need = free(), kit.www / "toko", kit.home / "Documents/surat.txt"
    d.mkdir()
    (d / "app.py").write_text(APP % {"home": kit.home, "port": port, "first": f"open('{need}')"})
    kit.ok("worker", "add", "toko", "--dir", d, "--cmd", "/usr/bin/python3 app.py")
    kit.ok("site", "add", "toko", port)
    assert kit.get(port)["situs"] == "-"
    need.unlink()
    out = kit.bad("isolate", "on", "toko")
    assert "PERINGATAN: isolasi dibatalkan, tetapi toko belum berjalan seperti semula: FileNotFoundError" in out and "berjalan seperti semula\n" not in out
    assert told(kit)["state"] == "failed"
    need.write_text("isi")
    kit.ok("isolate", "off", "toko")
    assert told(kit)["state"] == "off" and kit.get(port) == FREE


@pytest.mark.parametrize("where", ["isolate.start_php", "isolate.load_config", "isolate.start_tasks"])
@pytest.mark.parametrize("how", ["error", "term"])
def test_a_command_that_stops_halfway_leaves_the_site_as_it_was(shop, where, how):
    job(shop)
    before = agents(shop), definition(shop), (shop.sites / "toko.conf").read_text().replace(sock_of(shop), "")
    (shop.d / "hasil.json").unlink()
    shop.cut(where, how)
    shop.bad("isolate", "on", "toko")
    assert not (shop.tmp / "cut").exists(), "the command came that far"
    assert (agents(shop), definition(shop), (shop.sites / "toko.conf").read_text().replace(sock_of(shop), "")) == before and "/s/toko/" not in sock_of(shop)
    assert told(shop)["state"] == "off" and job(shop) == FREE


@pytest.mark.parametrize("where", ["isolate.start_php", "isolate.load_config", "isolate.start_tasks"])
def test_a_command_that_was_killed_is_told_and_can_be_given_again(shop, where):
    job(shop)
    shop.cut(where, "kill")
    shop.lab("isolate", "on", "toko")
    assert told(shop)["state"] == "failed" and "belum selesai dinyalakan" in told(shop)["error"]
    (shop.d / "hasil.json").unlink()
    shop.ok("isolate", "on", "toko")
    assert told(shop)["state"] == "on" and page(shop)["situs"] == "toko" and job(shop) == BOXED

    shop.cut("isolate.start_tasks", "kill")
    shop.lab("isolate", "off", "toko")
    assert told(shop)["state"] == "failed" and "belum selesai dimatikan" in told(shop)["error"]
    (shop.d / "hasil.json").unlink()
    shop.ok("isolate", "off", "toko")
    assert told(shop)["state"] == "off" and job(shop) == FREE and "com.lab.isolate.toko" not in agents(shop)


def test_a_command_that_is_still_at_work_is_not_a_failure(shop):
    """The page can be opened while the site starts again, and Terminal can give a second command."""
    shop.ok("isolate", "on", "toko")
    f = shop.ops / "isolate/isolate.json"
    d = json.loads(f.read_text())
    d["sites"]["toko"]["done"] = False
    f.write_text(json.dumps(d))
    lock = shop.home / ".config/macminiops/deploy/toko.lock"
    with lock.open() as h:
        fcntl.flock(h, fcntl.LOCK_EX)
        assert told(shop)["state"] == "busy" and "error" not in told(shop)
    assert told(shop)["state"] == "failed"
    d["sites"]["toko"]["done"] = True
    f.write_text(json.dumps(d))
    for p in (shop.tmp / "s/toko").glob("*.sock"):
        p.unlink()
    with lock.open() as h:
        fcntl.flock(h, fcntl.LOCK_EX)
        assert told(shop)["state"] == "busy"
    assert told(shop)["state"] == "failed"
    shop.bad("isolate", "on", "../toko")
    assert not (lock.parent.parent / "toko.lock").exists()


# ---------------------------------------------------------------- what the owner allows


def test_the_owner_allows_a_folder_and_a_port_and_takes_them_back(shop):
    shop.ok("isolate", "on", "toko")
    docs = shop.home / "Documents"
    shop.ok("isolate", "allow", "toko", "read", docs)
    assert page(shop) | {"port": None} == {"situs": "toko", "surat": True, "lain": False, "tulis": False, "sendiri": True, "port": None}
    shop.ok("isolate", "allow", "toko", "write", docs)
    shop.ok("isolate", "allow", "toko", "port", shop.port)
    assert page(shop)["tulis"] and page(shop)["port"] and [(a["kind"], a["what"]) for a in told(shop)["allow"]] == [("read", str(docs)), ("write", str(docs)), ("port", str(shop.port))]
    for kind, what in (("read", docs), ("write", docs), ("port", shop.port)):
        shop.ok("isolate", "revoke", "toko", kind, what)
    assert not page(shop)["surat"] and not page(shop)["port"] and told(shop)["allow"] == []


def test_some_things_can_never_be_allowed(shop):
    shop.ok("isolate", "on", "toko")
    for x in (".ssh", "Library/Keychains", "MacPanel/backup"):
        (shop.home / x).mkdir(parents=True, exist_ok=True)
    closed = [".ssh", "Library/Keychains", ".config/macminiops", "MacPanel/server", "MacPanel/backup"]
    wide = ["", "Library", "MacPanel", "MacPanel/wwwroot"]
    for what in [*(shop.home / x for x in closed + wide), "/", "/Users", "Documents", shop.home / "tidak-ada", shop.home / "Documents/surat.txt"]:
        for kind in ("read", "write"):
            shop.bad("isolate", "allow", "toko", kind, what)
    link = shop.home / "Documents/pintas"
    link.symlink_to(shop.home / ".ssh")
    shop.bad("isolate", "allow", "toko", "read", link)
    for port in ("22", "9100", "9101", "0", "65536", "x", "-1"):
        shop.bad("isolate", "allow", "toko", "port", port)
    assert told(shop)["allow"] == []


def test_a_trial_writes_down_and_becomes_strict_by_itself(shop):
    shop.ok("isolate", "on", "toko", "--trial")
    assert told(shop)["state"] == "trial" and page(shop) | {"tulis": None} == {"situs": "toko", "surat": True, "lain": True, "tulis": None, "sendiri": True, "port": True}
    assert not page(shop)["tulis"], "writing outside is refused from the first day"
    shop.ok("isolate", "_renew")
    assert told(shop)["state"] == "trial"
    f = shop.ops / "isolate/isolate.json"
    d = json.loads(f.read_text())
    d["sites"]["toko"]["trial_until"] = 1
    f.write_text(json.dumps(d))
    assert "masa percobaannya selesai" in shop.ok("isolate", "_renew")
    assert told(shop)["state"] == "on" and not page(shop)["surat"] and shop.ok("isolate", "_renew") == ""


@pytest.mark.parametrize("setting", ["DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=%d\nDB_DATABASE=lain\n", "DATABASE_URL=mysql://a:b@127.0.0.1:%d/lain\n"])
def test_the_code_of_a_site_cannot_open_a_port_with_its_own_settings(port, setting):
    """.env is in the folder of the site, and its code can end its own PHP, after which launchd starts it again."""
    kit = Kit(tempfile.mkdtemp(prefix="m"), ports={"mariadb": port})
    try:
        (kit.home / "Documents").mkdir()
        d = kit.www / "toko"
        (d / "public").mkdir(parents=True)
        (d / "public/index.php").write_text(INDEX % {"home": kit.home, "port": port})
        kit.d, kit.port = d, port
        kit.ok("site", "add", "toko", d / "public", "--php", PHP)
        kit.ok("isolate", "on", "toko")
        (d / ".env").write_text(setting % port)
        kit.ok("isolate", "_php", "toko")
        assert not page(kit)["port"], "written by the site itself"
        kit.ok("isolate", "off", "toko")
        assert f"port {port} di Mac ini" in kit.ok("isolate", "on", "toko")
        assert page(kit)["port"], "the owner turned it on with these settings"
    finally:
        kit.close()


# ---------------------------------------------------------------- what others do to the site


def test_nginx_follows_no_link_of_an_isolated_site(shop):
    """nginx runs outside the box. What it answers then is in test_nginxlinks.py."""
    f, conf = shop.ops / "nginx/links/toko.conf", shop.sites / "toko.conf"
    before = conf.read_text().replace(sock_of(shop), "")
    (shop.d / "public/keluar").symlink_to(shop.home / "Documents")
    assert "PERINGATAN: tautan keluar di folder yang dilayani tidak disajikan" in shop.ok("isolate", "on", "toko")
    assert conf.read_text().count(f"include {f};") == conf.read_text().count("server {") == 2 and "location" not in f.read_text()
    (shop.d / "simpan").mkdir()
    (shop.d / "public/berkas").symlink_to("../simpan")
    shop.ok("isolate", "_php", "toko")  # what a deploy does after its steps
    assert "location ^~ /berkas/ {" in f.read_text()
    shop.ok("isolate", "off", "toko")
    assert conf.read_text().replace(sock_of(shop), "") == before and not f.exists()


def test_a_config_that_is_written_with_the_shared_php_leads_to_the_box_again(shop):
    """The panel or an editor saved it, or it came out of a backup."""
    shop.ok("isolate", "on", "toko")
    f = shop.sites / "toko.conf"
    f.write_text(f.read_text().replace(sock_of(shop), f"/opt/homebrew/var/run/php-fpm-dev-{PHP}.sock"))
    shop.ok("nginx", "reload")
    assert sock_of(shop) == str(shop.tmp / f"s/toko/php-fpm-dev-{PHP}.sock")


def test_a_config_that_leads_to_a_box_of_a_site_that_has_none_uses_the_shared_php(shop):
    f = shop.sites / "toko.conf"
    f.write_text(f.read_text().replace(sock_of(shop), str(shop.tmp / f"s/toko/php-fpm-dev-{PHP}.sock")))
    shop.ok("nginx", "reload")
    assert sock_of(shop) == str(shop.tmp / f"r/php-fpm-dev-{PHP}.sock")


def test_a_php_without_its_agent_comes_back(shop):
    """A backup has the record and not the agent."""
    shop.ok("isolate", "on", "toko")
    (shop.home / "Library/LaunchAgents/com.lab.isolate.toko.plist").unlink()
    assert "OK: toko dimulai ulang" in shop.ok("isolate", "_renew") and page(shop)["situs"] == "toko"


def test_a_new_worker_of_an_isolated_site_is_in_the_box_from_the_start(shop):
    shop.ok("isolate", "on", "toko")
    (shop.d / "hasil.json").unlink(missing_ok=True)
    (shop.d / "tugas.py").write_text(TASK.replace("hasil.json", "baru.json") % {"home": shop.home})
    shop.ok("job", "add", "baru", "--dir", shop.d, "--cmd", "/usr/bin/python3 tugas.py", "--every", "1h")
    for _ in range(100):
        if (shop.d / "baru.json").exists() and (shop.d / "baru.json").read_text():
            break
        shop.wait(0.1)
    assert json.loads((shop.d / "baru.json").read_text()) == BOXED


def test_a_removed_site_leaves_nothing_that_runs(shop):
    """Its folder stays, and what somebody left behind in it would run outside the box."""
    shop.ok("isolate", "on", "toko")
    out = shop.ok("site", "remove", "toko")
    assert "job 'bersih' dijeda" in out and agents(shop) == [] and not (shop.ops / "isolate/toko").exists()
    assert json.loads((shop.ops / "isolate/isolate.json").read_text())["sites"] == {} and (shop.d / "public/index.php").exists()


def test_a_damaged_record_starts_nothing(shop):
    shop.ok("isolate", "on", "toko")
    (shop.ops / "isolate/isolate.json").write_text("{")
    shop.ok("isolate", "status", "--json")
    assert json.loads(shop.out) == {"damaged": True, "sites": {}}
    for argv in (["on", "toko"], ["off", "toko"], ["allow", "toko", "port", "4000"], ["denied", "toko"], ["_serve", "toko"], ["_exec", "toko", "--", "/bin/echo", "jalan"]):
        assert "jalan" not in shop.bad("isolate", *argv).replace("dijalankan", ""), argv


# ---------------------------------------------------------------- sites without a box


def test_what_cannot_be_isolated_says_why(kit):
    d = kit.www / "statis"
    d.mkdir()
    (d / "index.html").write_text("halo")
    kit.ok("site", "add", "statis", d)
    kit.ok("site", "add", "luar", free())
    for name, why in (("statis", "static"), ("luar", "foreign"), ("panel", "missing"), ("tidak-ada", "missing")):
        assert told(kit, name) == {"state": "none", "why": why}
        kit.bad("isolate", "on", name)
    assert kit.ok("isolate", "on", "statis", "--if-possible") == ""
    assert "PERINGATAN: luar dibuka tanpa isolasi" in kit.ok("isolate", "on", "luar", "--if-possible")
    kit.bad("isolate", "on", "tidak-ada", "--if-possible")
