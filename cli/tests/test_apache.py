import os
import subprocess
from types import SimpleNamespace

import pytest
from labcli import apache


def test_vhost_has_htaccess_and_php_handler():
    v = apache.vhost_text("blog.lab", "/srv/www/blog", "8.4")
    assert "AllowOverride All" in v and "Require all granted" in v
    assert "php-fpm-dev-8.4.sock" in v and "ServerName blog.lab" in v
    assert "-Indexes" in v  # no directory listing


def test_vhost_without_php_has_no_handler():
    assert "SetHandler" not in apache.vhost_text("a.lab", "/srv/www/a")


@pytest.mark.parametrize("d", ["/a b/c", '/a"b', "/a\nb", "rel/path", "/a/../etc", "/a\0b"])
def test_vhost_rejects_dangerous_directory(d):
    with pytest.raises(SystemExit):
        apache.vhost_text("a.lab", d)


@pytest.mark.parametrize("h", ["A.lab", "a b", "a;b", "", "-a", "a\nServerName evil"])
def test_vhost_rejects_bad_host(h):
    with pytest.raises(SystemExit):
        apache.vhost_text(h, "/srv/www/a")


def test_vhost_rejects_bad_php():
    with pytest.raises(SystemExit):
        apache.vhost_text("a.lab", "/srv/www/a", "8.4;id")


def test_conf_is_loopback_only_and_denies_by_default():
    c = apache.conf_text()
    assert "Listen 127.0.0.1:8080" in c
    assert "\nListen 8080" not in c and "Listen 0.0.0.0" not in c
    assert "Require all denied" in c and "TraceEnable Off" in c and "ServerTokens Prod" in c
    assert c.count("LoadModule") == len(apache.MODULES)
    assert str(apache.SITES) in c


@pytest.mark.parametrize("act", ["config", "site-add"])
def test_without_apache_nothing_is_written(tmp_path, monkeypatch, capsys, act):
    monkeypatch.setattr(apache, "HTTPD", str(tmp_path / "missing/httpd"))
    monkeypatch.setattr(apache, "write_conf", lambda: pytest.fail("the configuration of a program that is not there was written"))
    with pytest.raises(SystemExit) as e:
        apache.apache(SimpleNamespace(act=act, name="shop", host="shop.lab", dir="/srv/shop", php=None))
    assert e.value.code and "macpanel app install httpd" in f"{e.value.code}{capsys.readouterr().err}"


def test_site_add_rolls_back_when_config_invalid(tmp_path, monkeypatch):
    monkeypatch.setattr(apache, "APACHE_DIR", tmp_path)
    monkeypatch.setattr(apache, "SITES", tmp_path / "sites")
    monkeypatch.setattr(apache, "CONF", tmp_path / "httpd.conf")
    monkeypatch.setattr(apache, "write_conf", lambda: (tmp_path / "sites").mkdir(exist_ok=True))
    monkeypatch.setattr(apache, "check", lambda: subprocess.CompletedProcess([], 1, "", "Syntax error"))
    with pytest.raises(SystemExit):
        apache.site_add("blog", "blog.lab", "/srv/www/blog")
    assert not (tmp_path / "sites" / "blog.conf").exists()


def test_site_remove_is_idempotent_and_validates(tmp_path, monkeypatch):
    monkeypatch.setattr(apache, "SITES", tmp_path)
    monkeypatch.setattr(apache, "graceful", lambda: None)
    (tmp_path / "blog.conf").write_text("x")
    apache.site_remove("blog")
    apache.site_remove("blog")
    assert not (tmp_path / "blog.conf").exists()
    with pytest.raises(SystemExit):
        apache.site_remove("../etc")


def test_stale_pid_file_never_signals_another_program(monkeypatch, tmp_path):
    """It used to be enough that "a process with that number exists": after a power cut, adding an Apache site could kill another program."""
    run = tmp_path / "var/run/httpd"
    run.mkdir(parents=True)
    monkeypatch.setattr(apache, "BREW_PREFIX", str(tmp_path))
    monkeypatch.setattr(apache, "HTTPD", str(tmp_path / "httpd-tidak-boleh-dipanggil"))
    assert not apache.running()
    (run / "httpd.pid").write_text(f"{os.getpid()}\n")
    assert not apache.running()
    apache.graceful()  # calling HTTPD would raise FileNotFoundError
    fake = tmp_path / "httpd"
    fake.symlink_to("/bin/sleep")
    p = subprocess.Popen([str(fake), "20"])
    try:
        (run / "httpd.pid").write_text(f"{p.pid}\n")
        assert apache.running()
    finally:
        p.kill()
        p.wait()
