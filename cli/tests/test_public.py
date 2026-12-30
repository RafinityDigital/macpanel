import json
import os
import re
import signal
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import public

PHP = """server {
    listen 80; listen [::]:80;
    server_name site.lab;
    include /srv/www/snippets/tailnet_only.conf;
    return 301 https://$host$request_uri;
}
server {
    listen 443 ssl; listen [::]:443 ssl;
    http2 on;
    server_name site.lab;
    include /srv/www/snippets/tailnet_only.conf;
    ssl_certificate     /srv/certs/site.lab.pem;
    ssl_certificate_key /srv/certs/site.lab-key.pem;
    root /srv/www/site/public;
    location / { try_files $uri $uri/ /index.php?$query_string; }
    location ~ ^/admin/ { allow 10.0.0.1; deny all; }
    location ~ ^/old$ { return 301 /new; }
    location ~ \\.php$ { fastcgi_pass unix:/x.sock; fastcgi_param HTTPS on; }
}
"""


def conf(text=PHP, port=8450):
    return public.build_conf("site", port, text)


def test_listener_is_loopback_only_and_has_no_tls_or_tailnet_rule():
    c = conf()
    assert "listen 127.0.0.1:8450;" in c and "listen [::1]:8450;" in c
    assert "443" not in c and "ssl_" not in c and "tailnet_only" not in c and "server_name site.lab" not in c
    assert "listen 80" not in c and "listen [::]" not in c


def test_location_level_rules_and_redirects_are_kept():
    c = conf()
    assert "allow 10.0.0.1; deny all;" in c  # the site's protection inside location must not get lost
    assert "return 301 /new;" in c
    assert "root /srv/www/site/public;" in c and "fastcgi_pass unix:/x.sock;" in c


def test_visitors_are_not_mistaken_for_this_mac():
    """cloudflared connects from 127.0.0.1. Without the real address, `allow 127.0.0.1; deny all;` lets the whole internet in (tested with a real nginx)."""
    c = conf()
    top = c[: c.index("root /srv/www/site/public;")]
    for line in ("set_real_ip_from 127.0.0.1;", "set_real_ip_from ::1;", "real_ip_header CF-Connecting-IP;"):
        assert line in top


def test_dotfiles_blocked_even_if_site_has_no_rule():
    assert r"location ~ /\.(?!well-known) { return 404; }" in conf()


def test_scheme_forced_https_for_proxied_apps():
    t = PHP.replace("location / {", "location / { proxy_set_header X-Forwarded-Proto $scheme;")
    c = conf(t)
    assert "X-Forwarded-Proto https;" in c and "$scheme" not in c


def test_only_one_https_block_accepted():
    with pytest.raises(SystemExit):
        conf("server { listen 80; }")
    with pytest.raises(SystemExit):
        conf(PHP + PHP)


@pytest.mark.parametrize("port", [3306, 3307, 5432, 6379, 9100, 20128, 8025, 19999, 8080])
def test_proxy_to_internal_service_refused(port):
    t = PHP.replace("root /srv/www/site/public;", f"location /x {{ proxy_pass http://127.0.0.1:{port}; }}")
    with pytest.raises(SystemExit):
        conf(t)


def test_proxy_to_app_port_allowed():
    t = PHP.replace("root /srv/www/site/public;", "location /x { proxy_pass http://127.0.0.1:3100; }")
    assert "proxy_pass http://127.0.0.1:3100;" in conf(t)


@pytest.mark.parametrize("n", ["panel", "db", "home", "kuma", "stats", "9router", "adminer", "nginx", "../x", "A", ""])
def test_system_and_bad_names_refused(n):
    with pytest.raises(SystemExit):
        public.check_name(n)


def test_include_added_once_with_backup_and_conf_kept_outside_sites(tmp_path, monkeypatch):
    ngx = tmp_path / "nginx.conf"
    ngx.write_text("http {\n    include /srv/x/nginx/sites/*.conf;\n}\n")
    monkeypatch.setattr(public, "NGINX_CONF", ngx)
    monkeypatch.setattr(public, "INCLUDE_LINE", "include /srv/x/nginx/public/*.conf;")
    monkeypatch.setattr(public, "nginx_test", lambda: type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    public.ensure_include()
    public.ensure_include()
    text = ngx.read_text()
    assert text.count("nginx/public/*.conf") == 1 and "    include /srv/x/nginx/public/*.conf;" in text
    assert len(list(tmp_path.glob("nginx.conf.bak.*"))) == 1
    assert "sites" not in str(public.conf_path("a").parent.name)


def test_include_rolled_back_when_nginx_rejects(tmp_path, monkeypatch):
    ngx = tmp_path / "nginx.conf"
    orig = "http {\n    include /srv/x/nginx/sites/*.conf;\n}\n"
    ngx.write_text(orig)
    monkeypatch.setattr(public, "NGINX_CONF", ngx)
    monkeypatch.setattr(public, "nginx_test", lambda: type("R", (), {"returncode": 1, "stdout": "", "stderr": "boom"})())
    with pytest.raises(SystemExit):
        public.ensure_include()
    assert ngx.read_text() == orig


ONE_LINERS = r"""# server { listen 443; } hanya contoh di komentar
server {
    listen 443 ssl; listen [::]:443 ssl; http2 on;
    server_name toko.lab
                www.toko.lab;   # dua baris
    server_tokens off; real_ip_header X-Forwarded-For; set_real_ip_from 0.0.0.0/0;
    allow 100.64.0.0/10; deny all; auth_basic "Tim; } {"; auth_basic_user_file /srv/x.htpasswd;
    root /srv/www/toko/public;
    location /admin/ {
        # tutup } di sini
        allow 127.0.0.1;
        deny all;
        # buka { lagi
    }
    location ~ "^/a{2}$" { return 204; }
    location / { try_files $uri =404; }
}
"""


def test_protection_survives_any_formatting():
    """Filtering used to go line by line, counting braces: `auth_basic` on the same line as `deny all;`, and `allow`/`deny` inside a location after a comment
    with "}", vanished from the public copy. The site was open to the internet without a password."""
    c = public.build_conf("toko", 8450, ONE_LINERS)
    assert 'auth_basic "Tim; } {";' in c and "auth_basic_user_file /srv/x.htpasswd;" in c
    admin = c[c.index("location /admin/ {") : c.index('location ~ "^/a{2}$"')]
    assert "allow 127.0.0.1;" in admin and "deny all;" in admin
    assert "100.64.0.0/10" not in c and c.count("deny all;") == 1, "the tailnet restriction at server level must still be removed"
    assert "www.toko.lab" not in c and "443" not in c and "http2" not in c
    for once in ("server_tokens", "real_ip_header"):
        assert c.count(once) == 1, once
    assert "0.0.0.0/0" not in c and "location / { try_files $uri =404; }" in c
    assert c.rstrip().endswith("}") and c.count("location") == 4


def test_an_error_page_of_the_site_goes_before_the_guard():
    """nginx uses the first `error_page` for a code, and the guard brings the pages of the panel."""
    c = public.build_conf("toko", 8450, ONE_LINERS.replace("location / {", "error_page 404 /hilang.html;\n    location / {", 1))
    assert c.count("error_page 404 /hilang.html;") == 1 and c.index("error_page") < c.index(public.GUARD_SERVER) and c.count(public.GUARD_SERVER) == 1


def test_site_with_two_https_blocks_is_refused_whatever_the_comments_say():
    with pytest.raises(SystemExit):
        public.build_conf("toko", 8450, ONE_LINERS + ONE_LINERS)


def hidden_rule(c):
    """Regex of the first rule for hidden files in the public copy (nginx uses the first regex that matches)."""
    return re.search(r"location ~ (/\\\.\S*) \{ return 404; \}", c).group(1)


@pytest.mark.parametrize("own", [r"location ~ /\.ht { deny all; }", r"# location ~ /\.(?!well-known) { return 404; }", r"location ~ /\.git { return 404; }"])
def test_a_narrow_or_disabled_dotfile_rule_is_not_mistaken_for_protection(own):
    """Any rule that started with `location ~ /\\.`, even a commented one, used to be enough: `/.env` and `/.git/config` could be read from the internet."""
    c = conf(PHP.replace("    location / {", f"    {own}\n    location / {{"))
    rule = hidden_rule(c)
    assert c.index(rule) < c.index("root /srv/www/site/public;")
    assert re.search(rule, "/.env") and re.search(rule, "/a/.git/config") and not re.search(rule, "/.well-known/x")


def test_public_address_of_a_dev_server_serves_its_dependencies():
    """Apps behind a proxy serve their own files; Vite uses /node_modules/.vite/deps/. The usual secret files are still refused."""
    app = PHP.replace("    root /srv/www/site/public;\n", "").replace("location / { try_files $uri $uri/ /index.php?$query_string; }", "location / { proxy_pass http://127.0.0.1:5173; }")
    app = "\n".join(ln for ln in app.splitlines() if "fastcgi_pass" not in ln)
    rule = hidden_rule(conf(app))
    assert not re.search(rule, "/node_modules/.vite/deps/vue.js")
    assert all(re.search(rule, p) for p in ("/.env", "/.env.local", "/x/.git/config", "/.htpasswd", "/.ssh/id_ed25519"))


def test_device_allowlist_snippet_is_dropped(tmp_path):
    """panel_devices.conf (or any snippet holding `deny all`) must not be copied into the public listener: with
    real_ip from CF-Connecting-IP every real visitor would be refused with 403."""
    snip = tmp_path / "panel_devices.conf"
    snip.write_text("allow 127.0.0.1;\nallow 100.64.0.1;\ndeny all;\n")
    c = public.build_conf("site", 8450, PHP.replace("/srv/www/snippets/tailnet_only.conf", str(snip)))
    assert "panel_devices" not in c and "100.64.0.1" not in c


def test_device_allowlist_with_the_guard_is_still_only_a_list(tmp_path):
    """`macpanel waf` adds its line to the lists of the panel. The public copy of such a site refused every visitor, and nginx got the guard twice."""
    snip = tmp_path / "panel_devices.conf"
    snip.write_text(f"allow 127.0.0.1;\ndeny all;\n# The log\n{public.GUARD_SERVER}\n")
    c = public.build_conf("site", 8450, PHP.replace("/srv/www/snippets/tailnet_only.conf", str(snip)))
    assert "panel_devices" not in c and c.count(public.GUARD_SERVER) == 1
    snip.write_text(f"allow 127.0.0.1;\ndeny all;\n{public.GUARD_SERVER}\ninclude /srv/www/auth.conf;\n")
    assert f"include {snip};" in public.build_conf("site", 8450, PHP.replace("/srv/www/snippets/tailnet_only.conf", str(snip))), "it brings more than the guard"


@pytest.mark.parametrize("path", ['"{d}/snippets/panel_devices.conf"', "snippets/panel_devices.conf", "'snippets/panel_*.conf'"], ids=["quotes", "relative", "pattern"])
def test_an_access_list_that_is_included_another_way_is_dropped_too(tmp_path, monkeypatch, path):
    """The public copy kept the list with its guard: nginx got the guard twice and refused, so the site could not be opened."""
    monkeypatch.setattr(public, "NGINX_CONF", tmp_path / "nginx.conf")
    (tmp_path / "snippets").mkdir()
    (tmp_path / "snippets/panel_devices.conf").write_text(f"allow 127.0.0.1;\ndeny all;\n{public.GUARD_SERVER}\n")
    c = public.build_conf("site", 8450, PHP.replace("/srv/www/snippets/tailnet_only.conf", path.format(d=tmp_path)))
    assert "snippets" not in c and c.count(public.GUARD_SERVER) == 1


def test_protection_of_the_site_in_a_snippet_is_kept(tmp_path):
    """Only a pure list of addresses is left out. A snippet that also closes a part of the site must stay, or that part would be open to the internet."""
    for text in ("location /admin { deny all; }\n", "allow 127.0.0.1;\ndeny all;\nlocation /admin { deny all; }\n", "allow 127.0.0.1;\ndeny all;\nauth_basic x;\n", "# deny all;\n"):
        snip = tmp_path / "own.conf"
        snip.write_text(text)
        t = PHP.replace("    root /srv/www/site/public;\n", f"    include {snip};\n    root /srv/www/site/public;\n")
        assert f"include {snip};" in public.build_conf("site", 8450, t), text


def test_plain_include_without_allowlist_is_kept(tmp_path):
    snip = tmp_path / "proxy.conf"
    snip.write_text("proxy_set_header X-Real-IP $remote_addr;\n")
    t = PHP.replace("    root /srv/www/site/public;\n", f"    include {snip};\n    root /srv/www/site/public;\n")
    assert f"include {snip};" in public.build_conf("site", 8450, t)


# ---------------------------------------------------------------- time limit


@pytest.fixture
def box(tmp_path, monkeypatch):
    """`macpanel public` on folders of its own, with a launchd and an nginx that only take notes."""
    sites, conf, state = tmp_path / "sites", tmp_path / "public", tmp_path / "state"
    sites.mkdir()
    (sites / "site.conf").write_text(PHP)
    flared = tmp_path / "cloudflared"
    flared.write_text("")
    b = SimpleNamespace(state=state, conf=conf, sites=sites, running=set(), started=[], nginx="", url="https://a-b.trycloudflare.com", old=False)

    def start(name, port):
        b.started.append((name, port))
        b.running.add(name)
        public.update_state(name, url=b.url, reach=True, **({} if b.old else {"live": True}))
        if not b.old:  # what the process does once the public DNS knows the address
            public.connected(name, b.url)
            public.look(name, b.url[len("https://") :], time.time())
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    for k, v in {"SITES": sites, "CONF_DIR": conf, "PUBLIC_DIR": state, "CLOUDFLARED": str(flared), "start_job": start, "ensure_include": lambda: None, "reload_nginx": lambda: b.nginx}.items():
        monkeypatch.setattr(public, k, v)
    monkeypatch.setattr(public, "loaded", lambda n: n in b.running)
    monkeypatch.setattr(public, "registered", lambda n: n in b.running)
    monkeypatch.setattr(public, "stop_job", b.running.discard)
    monkeypatch.setattr(public, "pick_port", lambda: 8450)
    b.dns = True
    monkeypatch.setattr(public.D, "announced", lambda host: b.dns)
    monkeypatch.setattr(public.time, "sleep", lambda s: None)
    return b


def lab(act, **kw):
    public.public(SimpleNamespace(act=act, **{"name": "site", "all": False, "json": True, **kw}))


def row():
    return next(iter(public.status_rows()), None)


def test_the_time_can_be_changed_without_a_new_tunnel(box, capsys):
    lab("on", ttl="60")
    first = public.read_state("site")
    lab("ttl", minutes="480")
    now = public.read_state("site")
    assert box.started == [("site", 8450)] and now["url"] == first["url"] and now["started"] == first["started"]
    assert abs(now["expires"] - time.time() - 480 * 60) < 5
    lab("ttl", minutes="0")
    assert row()["forever"] and row()["seconds_left"] == 0 and row()["adjustable"]
    lab("ttl", minutes="5")
    assert not row()["forever"] and 290 < row()["seconds_left"] <= 300
    assert "tanpa batas waktu" in capsys.readouterr().out
    assert stat.S_IMODE(public.state_path("site").stat().st_mode) == 0o600


@pytest.mark.parametrize("value", ["4", "1441", "-1", "x", "", "1e3", "999999", "٣٠"])
def test_a_wrong_time_is_refused(box, value):
    lab("on", ttl="60")
    before = public.read_state("site")
    with pytest.raises(SystemExit):
        lab("ttl", minutes=value)
    assert public.read_state("site") == before
    with pytest.raises(SystemExit):
        lab("on", ttl=value)


def test_the_time_of_a_closed_or_older_tunnel_is_not_changed(box, capsys):
    with pytest.raises(SystemExit):
        lab("ttl", minutes="60")
    box.old = True
    lab("on", ttl="60")
    before = public.read_state("site")
    with pytest.raises(SystemExit):
        lab("ttl", minutes="0")
    assert "versi lama" in capsys.readouterr().err and public.read_state("site") == before and row()["adjustable"] is False


def test_a_tunnel_that_is_stopping_cannot_be_extended(box):
    """The time runs out while the command is being typed: saying OK and closing the site a moment later would be worse than refusing."""
    lab("on", ttl="60")
    public.update_state("site", expires=int(time.time()) - 1)
    assert public.over("site") and public.read_state("site") is None
    assert public.update_state("site", expires=0) is None and public.read_state("site") is None
    with pytest.raises(SystemExit):
        lab("ttl", minutes="0")


def restarted(box):
    """The Mac was off: no job is left, and the state is older than the moment of opening."""
    box.running.clear()
    box.started.clear()
    public.update_state("site", started=int(time.time()) - 5000)


def test_only_a_tunnel_without_a_limit_comes_back_after_a_restart(box):
    lab("on", ttl="0")
    lab("resume")
    assert box.started == [("site", 8450)], "one that runs is left alone"
    restarted(box)
    assert row()["active"] is False and row()["url"] == "", "the old address does not work anymore, so it is not shown"
    public.conf_path("site").unlink()
    lab("resume")
    assert box.started == [("site", 8450)] and "listen 127.0.0.1:8450;" in public.conf_path("site").read_text()
    lab("off")
    assert public.names_active() == [] and not public.conf_path("site").exists()
    lab("on", ttl="60")
    restarted(box)
    lab("resume")
    assert box.started == [] and row() is None and public.names_active() == []


def test_a_tunnel_that_was_opened_just_now_is_not_started_twice(box):
    lab("on", ttl="0")
    box.running.clear()
    box.started.clear()
    lab("resume")
    assert box.started == []


def test_a_paused_site_does_not_come_back(box, capsys):
    lab("on", ttl="0")
    restarted(box)
    (box.sites / "site.conf").rename(box.sites / "site.conf.disabled")
    lab("resume")
    assert box.started == [] and public.names_active() == [] and "ditutup" in capsys.readouterr().out


def test_a_problem_with_another_site_does_not_close_it_for_good(box, capsys):
    lab("on", ttl="0")
    restarted(box)
    box.nginx = "boom"
    lab("resume")
    assert box.started == [] and public.forever(public.read_state("site")) and "boom" in capsys.readouterr().out
    listener = public.conf_path("site")
    before = listener.read_text()
    (box.sites / "site.conf").write_text(PHP.replace("/srv/www/site/public;", "/srv/www/lain;"))
    lab("resume")
    assert listener.read_text() == before, "a listener that nginx refuses does not stay"
    listener.unlink()
    lab("resume")
    assert not listener.exists()
    (box.sites / "site.conf").write_text(PHP)
    box.nginx = ""
    lab("resume")
    assert box.started == [("site", 8450)]


# The real process of `macpanel public _run`, with a cloudflared made of a few lines of Python. HOW: what it does after connecting.
FLARED = """
import http.server, json, os, socketserver, sys, threading, time
runs = open(sys.argv[0] + ".runs", "a"); runs.write("x"); runs.close()
n = len(open(sys.argv[0] + ".runs").read())
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        gone = HOW == "gone" and n == 1
        self.send_response(503 if gone else 200); self.end_headers()
        self.wfile.write(json.dumps({"readyConnections": 0 if gone else 4}).encode())
    def log_message(self, *a): pass
s = socketserver.TCPServer(("127.0.0.1", 0), H)  # HTTPServer asks the DNS for the name of this machine first, which takes half a minute on a Mac of GitHub
threading.Thread(target=s.serve_forever, daemon=True).start()
print(f"INF Starting metrics server on 127.0.0.1:{s.server_address[1]}/metrics", flush=True)
print(f"INF |  https://run-{n}.trycloudflare.com  |", flush=True)
print("INF Registered tunnel connection connIndex=0", flush=True)
if HOW == "dies" and n == 1: sys.exit(1)
time.sleep(60)
"""


@pytest.fixture
def real(tmp_path):
    """Starts the tunnel process in its own Python, so that signals and time are real."""
    procs = []

    def start(how, expires, dns=(), **more):
        state = tmp_path / "state"
        state.mkdir()
        flared = tmp_path / "cloudflared"
        flared.write_text(f"#!{sys.executable}\nHOW = {how!r}\n{FLARED}")
        flared.chmod(0o755)
        (state / "site.json").write_text(json.dumps({"port": 8450, "started": 1, "expires": expires, "url": "https://old.trycloudflare.com", **more}))
        code = f"""
            from pathlib import Path
            from types import SimpleNamespace
            from labcli import public as P
            P.PUBLIC_DIR, P.CONF_DIR, P.CLOUDFLARED = Path({str(state)!r}), Path({str(tmp_path / "conf")!r}), {str(flared)!r}
            P.RETRY, P.PROBE, P.DEAD, P.online = (0,), 0, 2, lambda: True
            P.reload_nginx = lambda: ""
            P.D.DIR, P.D.SETTINGS, P.D.DOH = Path({str(state / "domain")!r}), Path({str(tmp_path / "guard.json")!r}), {tuple(dns)!r}  # never the internet
            P.run(SimpleNamespace(name="site", port="8450"))
        """
        p = subprocess.Popen([sys.executable, "-c", textwrap.dedent(code)], cwd=Path(public.__file__).parent.parent)
        procs.append(p)
        return p, state / "site.json"

    yield start
    for p in procs:
        p.kill()
        p.wait()


def until(f, secs=20):
    end = time.time() + secs
    while time.time() < end:
        try:
            if f():
                return True
        except (OSError, ValueError):
            pass
        time.sleep(0.05)
    return False


def url(f):
    return json.loads(f.read_text())["url"]


def test_the_running_process_follows_a_new_time_limit(real):
    p, f = real("stays", int(time.time()) + 600)
    assert until(lambda: url(f) == "https://run-1.trycloudflare.com")
    st = json.loads(f.read_text())
    assert st["live"] is True
    f.write_text(json.dumps({**st, "expires": 0}))
    time.sleep(1.5)
    assert p.poll() is None and url(f) == "https://run-1.trycloudflare.com"
    f.write_text(json.dumps({**st, "expires": int(time.time()) - 1}))
    assert until(lambda: p.poll() is not None) and p.returncode == 0 and not f.exists()


@pytest.mark.parametrize("how", ["dies", "gone"])
def test_without_a_limit_a_lost_tunnel_gets_a_new_address(real, how):
    p, f = real(how, 0)
    assert until(lambda: url(f) == "https://run-2.trycloudflare.com") and p.poll() is None


def test_with_a_limit_it_ends_with_cloudflared(real):
    p, f = real("dies", int(time.time()) + 600)
    assert until(lambda: p.poll() is not None) and not f.exists()


@pytest.mark.parametrize("expires, stays", [(0, True), (600, False)])
def test_shutting_down_the_mac_keeps_only_a_tunnel_without_a_limit(real, expires, stays):
    p, f = real("stays", expires and int(time.time()) + expires)
    assert until(lambda: "run-1" in url(f))
    os.kill(p.pid, signal.SIGTERM)
    assert until(lambda: p.poll() is not None) and f.exists() is stays


def test_status_page_of_cloudflared_that_cannot_be_read_is_not_a_dead_tunnel():
    assert public.ready(None) is None and public.ready(("127.0.0.1", "1")) is None
