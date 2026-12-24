import re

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
    assert "allow 10.0.0.1; deny all;" in c  # perlindungan situs di dalam location tidak boleh hilang
    assert "return 301 /new;" in c
    assert "root /srv/www/site/public;" in c and "fastcgi_pass unix:/x.sock;" in c


def test_visitors_are_not_mistaken_for_this_mac():
    """cloudflared tersambung dari 127.0.0.1. Tanpa alamat asli, `allow 127.0.0.1; deny all;` meloloskan seluruh internet (diuji dengan nginx sungguhan)."""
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
    """Dulu disaring per baris dengan menghitung kurung: `auth_basic` yang sebaris dengan `deny all;`, dan `allow`/`deny` di dalam location sesudah
    komentar berisi "}", hilang dari salinan publiknya. Situsnya terbuka ke internet tanpa kata sandi."""
    c = public.build_conf("toko", 8450, ONE_LINERS)
    assert 'auth_basic "Tim; } {";' in c and "auth_basic_user_file /srv/x.htpasswd;" in c
    admin = c[c.index("location /admin/ {") : c.index('location ~ "^/a{2}$"')]
    assert "allow 127.0.0.1;" in admin and "deny all;" in admin
    assert "100.64.0.0/10" not in c and c.count("deny all;") == 1, "pembatas tailnet di tingkat server tetap dibuang"
    assert "www.toko.lab" not in c and "443" not in c and "http2" not in c
    for once in ("server_tokens", "real_ip_header"):
        assert c.count(once) == 1, once
    assert "0.0.0.0/0" not in c and "location / { try_files $uri =404; }" in c
    assert c.rstrip().endswith("}") and c.count("location") == 4


def test_site_with_two_https_blocks_is_refused_whatever_the_comments_say():
    with pytest.raises(SystemExit):
        public.build_conf("toko", 8450, ONE_LINERS + ONE_LINERS)


def hidden_rule(c):
    """Regex aturan berkas tersembunyi yang pertama di salinan publik (nginx memakai regex pertama yang cocok)."""
    return re.search(r"location ~ (/\\\.\S*) \{ return 404; \}", c).group(1)


@pytest.mark.parametrize("own", [r"location ~ /\.ht { deny all; }", r"# location ~ /\.(?!well-known) { return 404; }", r"location ~ /\.git { return 404; }"])
def test_a_narrow_or_disabled_dotfile_rule_is_not_mistaken_for_protection(own):
    """Dulu aturan apa pun yang diawali `location ~ /\\.`, juga yang dikomentari, dianggap cukup: `/.env` dan `/.git/config` terbaca dari internet."""
    c = conf(PHP.replace("    location / {", f"    {own}\n    location / {{"))
    rule = hidden_rule(c)
    assert c.index(rule) < c.index("root /srv/www/site/public;")
    assert re.search(rule, "/.env") and re.search(rule, "/a/.git/config") and not re.search(rule, "/.well-known/x")


def test_public_address_of_a_dev_server_serves_its_dependencies():
    """Aplikasi di balik proxy melayani berkasnya sendiri; Vite memakai /node_modules/.vite/deps/. Berkas rahasia yang lazim tetap ditolak."""
    app = PHP.replace("    root /srv/www/site/public;\n", "").replace("location / { try_files $uri $uri/ /index.php?$query_string; }", "location / { proxy_pass http://127.0.0.1:5173; }")
    app = "\n".join(ln for ln in app.splitlines() if "fastcgi_pass" not in ln)
    rule = hidden_rule(conf(app))
    assert not re.search(rule, "/node_modules/.vite/deps/vue.js")
    assert all(re.search(rule, p) for p in ("/.env", "/.env.local", "/x/.git/config", "/.htpasswd", "/.ssh/id_ed25519"))
