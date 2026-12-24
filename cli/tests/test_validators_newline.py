"""Validator nama tidak boleh menerima baris baru di akhir: di Python `$` cocok SEBELUM "\\n" penutup, jadi `re.match(r"^...$")`
meloloskan "api\\n". Nama seperti itu berakhir di nama berkas plist, label launchd, argumen brew, atau daftar perlindungan."""

import argparse

import pytest
from labcli import apache, autoupdate, clean, cleandetect, core, domain, laravel, pkg, regproxy, restore, updatecheck, worker

CASES = [
    (worker.TASK_NAME_RE, "api"),
    (core.SITE_NAME_RE, "toko"),
    (pkg.NAME_RE, "wget"),
    (pkg.FULL_RE, "oven-sh/bun/bun"),
    (pkg.DB_RE, "mysql@8.4"),
    (pkg.PHP_RE, "php@8.4"),
    (clean.WL_ID, "lc:com.acme.tool"),
    (clean.CAREFUL_BK, "unduh-mac"),
    (cleandetect.NAME_OK, "com.acme.tool"),
    (updatecheck.NPM_NAME, "pm2"),
    (updatecheck.MISE_SERIES, "22.1"),
    (updatecheck.HOMEPAGE, "https://contoh.example/a"),
    (updatecheck.RUNTIME_BREW, "go"),
    (updatecheck.SERVICE_BREW, "nginx"),
    (updatecheck.DB_BREW, "redis"),
    (autoupdate.CONTAINER, "colima"),
    (autoupdate.SECURITY, "nss"),
    (autoupdate.NETWORK, "tor"),
    (autoupdate.MANAGERS, "uv"),
    (apache.NAME_RE, "toko"),
    (apache.HOST_RE, "toko.lab"),
    (apache.PHP_RE, "8.4"),
    (domain.TLD_RE, "home.arpa"),
    (domain.ENV_KEY_RE, "APP_URL"),
    (laravel.VERSION_RE, "^12.0 || ^13.0"),
    (regproxy.PATH_OK, "/@acme%2ftool/-/tool-1.0.0.tgz"),
    (restore.DB_FORMULA, "mysql@8.4"),
    (restore.PHP_FORMULA, "php@8.4"),
]


@pytest.mark.parametrize("rx,good", CASES, ids=[f"{i}-{g}" for i, (_, g) in enumerate(CASES)])
def test_validators_reject_trailing_newline(rx, good):
    assert rx.match(good), "contoh sah harus tetap diterima"
    assert not rx.match(good + "\n"), f"{rx.pattern!r} menerima baris baru di akhir"


def test_worker_name_with_newline_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(worker, "LOGS", tmp_path / "logs")
    a = argparse.Namespace(dir=None, type="cmd", cmd="/bin/echo x", url=None, php=None, env=[], procs=1)
    with pytest.raises(SystemExit):
        worker.build("worker", "api\n", a)
    assert not (tmp_path / "logs").exists(), "ditolak sebelum membuat apa pun"


def test_whitelist_refuses_id_with_newline(tmp_path):
    wl = tmp_path / "wl.json"
    with pytest.raises(clean.CleanError, match="tidak sah"):
        clean.whitelist_add("lc:com.acme.tool\n", [], wl)
    wl.write_text('{"ids": ["go-build\\n"]}')
    with pytest.raises(clean.CleanError, match="tidak sah"):
        clean.load_whitelist(wl)


def test_detected_cache_folder_with_newline_in_name_is_locked():
    assert cleandetect.classify("com.acme.tool\n", {}, set())[0] == "terkunci"
