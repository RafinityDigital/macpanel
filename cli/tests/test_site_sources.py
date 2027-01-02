"""Sites from a new folder, an existing folder and a git repository, and deleting the folder: the REAL `macpanel site ...` and `macpanel deploy key|host|use-key`
in a sandbox (sitebox.py), with the real git against local repositories. git.contoh.example is rewritten to that folder; nothing touches the network."""

import contextlib
import json
import os
import re
import signal

import pytest
from sitebox import Box

pytestmark = pytest.mark.macos
HTTPS, SSH = "https://git.contoh.example/", "git@git.contoh.example:"
LARAVEL = {
    "artisan": "<?php\n",
    "public/index.php": "<?php\n",
    "composer.json": '{"require": {"php": "^8.2", "laravel/framework": "^12.0"}}',
    ".env.example": "APP_KEY=\nAPP_URL=http://localhost\nDB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=laravel\nDB_USERNAME=root\nDB_PASSWORD=\n",
}


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def state(box):
    return box.tree(), sorted(p.name for p in box.www.iterdir())


def conf(box, name):
    return (box.sites / f"{name}.conf").read_text()


def folders(box):
    return {f["path"]: f for f in json.loads(box.ok("site", "folders"))["folders"]}


# ---------------------------------------------------------------- new folder


def test_new_folder_site_is_live_with_a_removable_sample_page(box):
    out = box.ok("site", "new", "toko")
    assert "https://toko.lab" in out and f"root {box.www}/toko;" in conf(box, "toko")
    page = (box.www / "toko/index.html").read_text()
    assert "Hapus berkas contoh ini" in page and "Delete this sample file" in page and "<dd>index.html</dd>" in page and "/toko</dd>" in page
    box.ok("site", "new", "api", "--php", "8.3")
    assert f"root {box.www}/api/public;" in conf(box, "api") and "php-fpm-dev-8.3.sock" in conf(box, "api")
    assert "public/index.php" in (box.www / "api/public/index.php").read_text()


def test_new_folder_refuses_names_in_use_and_never_touches_that_folder(box):
    (box.www / "lama").mkdir()
    (box.www / "lama/data.txt").write_text("penting")
    before = state(box)
    assert "sudah dipakai" in box.bad("site", "new", "lama")
    assert "dicadangkan" in box.bad("site", "new", "panel")
    assert "belum terpasang" in box.bad("site", "new", "baru", "--php", "8.5")
    assert state(box) == before


@pytest.mark.parametrize("fail", ["mkcert-fail", "nginx-t-fail", "reload-fail"])
def test_new_folder_that_fails_leaves_nothing_and_can_be_retried(box, fail):
    before = state(box)
    box.flag(fail)
    assert "dibatalkan" in box.bad("site", "new", "toko", "--php", "8.4")
    assert state(box) == before
    box.flag(fail, False)
    box.ok("site", "new", "toko", "--php", "8.4")


# ---------------------------------------------------------------- existing folder


def test_folder_list_offers_only_folders_without_a_site(box):
    box.ok("site", "add", "dipakai", box.project("dipakai"), "--php", "8.3")
    box.ok("site", "add", "jeda", box.project("jeda", "static"))
    box.ok("site", "disable", "jeda")
    box.project("Toko Baru.v2")
    box.project("org/blog", "wp")
    box.project("org/halaman", "static")
    (box.www / ".cache").mkdir()
    (box.www / "kosong").mkdir()
    got = folders(box)
    assert sorted(got) == ["Toko Baru.v2", "kosong", "org/blog", "org/halaman"]
    assert got["org/blog"]["kind"] == "wordpress" or got["org/blog"]["kind"] == "php"
    assert (got["org/halaman"]["kind"], got["org/halaman"]["root"]) == ("static", ".")
    toko = got["Toko Baru.v2"]
    assert (toko["kind"], toko["root"], toko["php"], toko["name"]) == ("laravel", "public", "8.4", "toko-baru-v2")
    assert toko["usable"] is False, "nginx refuses a path with spaces; the UI has to say so before it is tried"
    assert got["kosong"]["kind"] == "empty"


def test_folder_whose_build_output_does_not_exist_yet_can_still_be_a_site(box):
    d = box.www / "web"
    d.mkdir()
    (d / "package.json").write_text('{"scripts": {"build": "vite build"}, "devDependencies": {"vite": "^7"}}')
    f = folders(box)["web"]
    assert (f["kind"], f["mode"], f["root"]) == ("build", "statis", "dist")
    assert "folder tidak ada" in box.bad("site", "add", "web", d / "dist")
    box.flag("nginx-t-fail")
    box.bad("site", "add", "web", d / "dist", "--build")
    assert not (d / "dist").exists(), "a failed run leaves no folder behind"
    box.flag("nginx-t-fail", False)
    box.ok("site", "add", "web", d / "dist", "--build")
    assert "belum di-build" in (d / "dist/index.html").read_text()
    info = json.loads(box.ok("deploy", "info", "web"))
    assert info["dir"] == str(d), "the project folder is the parent of dist, so the build step can run from the Deploy tab"
    assert "folder tidak ada" in box.bad("site", "add", "x", box.www / "tidak/ada", "--build")


# ---------------------------------------------------------------- git clone


def test_clone_makes_a_site_that_can_pull_later(box):
    work = box.repo("tim/toko.git", LARAVEL)
    box.ok("site", "clone", "toko", HTTPS + "tim/toko.git")
    d = box.www / "toko"
    assert (d / "artisan").exists() and f"root {d}/public;" in conf(box, "toko") and "php-fpm-dev-8.4.sock" in conf(box, "toko")
    info = json.loads(box.ok("deploy", "info", "toko"))
    assert info["laravel"] and info["git"]["deploy_key"] and info["git"]["remote"] and not info["git"]["ssh"]
    box.push(work, {"baru.txt": "isi"})
    box.ok("deploy", "run", "toko", "git_pull")
    assert (d / "baru.txt").read_text() == "isi"


def test_clone_takes_the_asked_branch(box):
    work = box.repo("tim/web.git", {"index.html": "utama"})
    box.git(work, "checkout", "-q", "-b", "uji/satu")
    box.push(work, {"index.html": "cabang"})
    box.ok("site", "clone", "web", HTTPS + "tim/web.git", "--branch", "uji/satu")
    assert (box.www / "web/index.html").read_text() == "cabang"


@pytest.mark.parametrize(
    "url",
    [
        "ext::sh -c touch% /tmp/x",
        "file:///etc",
        "/etc",
        "http://git.contoh.example/a/b",
        "git://git.contoh.example/a/b",
        "ssh://git@git.contoh.example/a/b",
        "-oProxyCommand=touch",
        "--upload-pack=touch",
        "git@-oProxyCommand=x:a/b",
        "https://-x/a",
        "https://git.contoh.example/../../etc",
        "https://git.contoh.example/a b",
        "https://git.contoh.example/a\nb",
        "https://git.contoh.example",
        "root@git.contoh.example:a/b",
        "",
    ],
)
def test_clone_refuses_every_other_kind_of_address(box, url):
    before = state(box)
    assert "alamat repositori" in box.bad("site", "clone", "toko", "--", url)
    assert state(box) == before and not [c for c in box.calls() if c.startswith("ssh")]


@pytest.mark.parametrize("url", ["https://orang:RAHASIA9@git.contoh.example/a/b.git", "https://RAHASIA9@git.contoh.example/a/b.git", "https://git.contoh.example/a/b.git?token=RAHASIA9"])
def test_address_with_credentials_is_refused_without_being_repeated(box, url):
    out = box.bad("site", "clone", "toko", url)
    assert "kunci deploy" in out and "RAHASIA9" not in out


def test_clone_that_fails_leaves_nothing_and_says_why(box):
    box.repo("tim/toko.git", LARAVEL)
    box.ok("site", "new", "lain")
    before = state(box)
    assert "cabang itu tidak ada" in box.bad("site", "clone", "toko", HTTPS + "tim/toko.git", "--branch", "tidak-ada")
    assert "repositori tidak ditemukan" in box.bad("site", "clone", "toko", HTTPS + "tim/salah.git")
    for fail in ("mkcert-fail", "nginx-t-fail"):
        box.flag(fail)
        assert "dibersihkan" in box.bad("site", "clone", "toko", HTTPS + "tim/toko.git")
        box.flag(fail, False)
    assert state(box) == before
    box.ok("site", "clone", "toko", HTTPS + "tim/toko.git")


def test_clone_stopped_halfway_leaves_nothing(box):
    box.repo("tim/toko.git", LARAVEL)
    before = state(box)
    box.flag("mkcert-slow")
    p = box.start("site", "clone", "toko", HTTPS + "tim/toko.git")
    box.wait_call("mkcert-slow")
    os.killpg(p.pid, signal.SIGTERM)
    out, _ = p.communicate(timeout=60)
    assert p.returncode != 0 and "dibersihkan" in out, out
    assert state(box) == before


@pytest.mark.parametrize(("act", "sig"), [("add", signal.SIGINT), ("new", signal.SIGINT), ("new", signal.SIGTERM)], ids=["add-INT", "new-INT", "new-TERM"])
def test_a_stopped_command_waits_for_the_script_that_is_still_cleaning_up(box, act, sig):
    """addsite.sh undoes its own work, but only after the step it is waiting for. Python used to SIGKILL it before that, and the Apache vhost stayed."""
    args = ["add", "toko", box.project("toko"), "--php", "8.4", "--apache"] if act == "add" else ["new", "toko", "--php", "8.4", "--apache"]
    look = lambda: (box.tree(box.sites, box.certs, box.vhosts), sorted(p.name for p in box.www.iterdir()))
    before = look()
    box.flag("mkcert-stubborn")
    p = box.start("site", *args)
    box.wait_call("mkcert-stubborn")
    os.killpg(p.pid, sig)
    p.communicate(timeout=60)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(p.pid, signal.SIGKILL)  # what the panel does to the rest of the group once lab has ended
    assert p.returncode != 0 and look() == before
    box.flag("mkcert-stubborn", False)
    box.ok("site", *args)


def test_clone_that_never_finishes_is_stopped_and_cleaned_up(box):
    box.repo("tim/toko.git", LARAVEL)
    ready(box)
    before = state(box)
    box.flag("ssh-slow")
    box.flag("git-limit", text="2 1000000")
    assert "belum selesai setelah" in box.bad("site", "clone", "toko", SSH + "tim/toko.git")
    assert state(box) == before
    box.flag("ssh-slow", False)
    box.ok("site", "clone", "toko", SSH + "tim/toko.git")


def test_hooks_submodules_and_owner_git_config_are_never_used(box):
    (box.home / ".gitconfig").write_text(f'[core]\n\thooksPath = {box.tmp}/hook\n[filter "x"]\n\tsmudge = touch {box.tmp}/filter-jalan\n')
    (box.tmp / "hook").mkdir()
    for h in ("post-checkout", "post-merge"):
        (box.tmp / "hook" / h).write_text(f"#!/bin/sh\ntouch {box.tmp}/hook-jalan\n")
        (box.tmp / "hook" / h).chmod(0o755)
    work = box.repo("tim/web.git", {"index.html": "x", ".gitattributes": "*.html filter=x\n", ".gitmodules": '[submodule "s"]\n\tpath = s\n\turl = https://git.contoh.example/tim/lain.git\n'})
    assert "submodule" in box.ok("site", "clone", "web", HTTPS + "tim/web.git")
    own = box.www / "web/.git/hooks/post-merge"
    own.parent.mkdir(exist_ok=True)
    own.write_text(f"#!/bin/sh\ntouch {box.tmp}/hook-jalan\n")
    own.chmod(0o755)
    box.push(work, {"index.html": "y"})
    box.ok("deploy", "run", "web", "git_pull")
    assert (box.www / "web/index.html").read_text() == "y"
    assert not (box.tmp / "hook-jalan").exists() and not (box.tmp / "filter-jalan").exists()


def test_repository_that_links_outside_itself_is_not_served(box):
    """nginx follows links: without this check, someone else's repository could expose any file on this Mac through its site."""
    box.repo("tim/jahat.git", {"index.html": "x"}, links=[("rahasia", "/etc")])
    before = state(box)
    assert "tautan yang menunjuk ke luar" in box.bad("site", "clone", "web", HTTPS + "tim/jahat.git")
    assert state(box) == before


def test_code_that_needs_its_own_process_is_kept_and_explained(box):
    box.repo("tim/api.git", {"go.mod": "module api\n", "main.go": "package main\n"})
    assert box.lab("site", "clone", "api", HTTPS + "tim/api.git") == 3
    assert "SEBAGIAN BERHASIL" in box.out and "macpanel site app api --folder api" in box.out
    assert box.out.splitlines()[-1] == "LANJUT: api", "the panel opens the next step with this line"
    assert (box.www / "api/main.go").exists() and not (box.sites / "api.conf").exists()
    assert folders(box)["api"]["kind"] == "app"


def test_php_version_follows_composer_json(box):
    box.repo("tim/lama.git", LARAVEL | {"composer.json": '{"require": {"php": "~8.3.0"}}'})
    box.ok("site", "clone", "lama", HTTPS + "tim/lama.git")
    assert "php-fpm-dev-8.3.sock" in conf(box, "lama")
    box.repo("tim/baru.git", LARAVEL | {"composer.json": '{"require": {"php": ">=8.5"}}'})
    assert "butuh PHP >=8.5" in box.bad("site", "clone", "baru", HTTPS + "tim/baru.git")
    assert not (box.www / "baru").exists()


# ---------------------------------------------------------------- deploy key and server fingerprint


def ready(box, *site):
    box.ok("deploy", "key", "--create", *site)
    fp = json.loads(box.ok("deploy", "host", "git.contoh.example", "--json"))["fingerprint"]
    box.ok("deploy", "host", "git.contoh.example", "--accept", fp)


def test_private_repository_needs_the_key_and_the_accepted_fingerprint(box):
    box.repo("tim/toko.git", LARAVEL)
    assert "kunci deploy belum dibuat" in box.bad("site", "clone", "toko", SSH + "tim/toko.git")
    box.ok("deploy", "key", "--create")
    assert "belum diterima" in box.bad("site", "clone", "toko", SSH + "tim/toko.git")
    assert not [c for c in box.calls() if c.startswith("ssh -")], "no connection before the fingerprint is accepted"
    ready(box)
    box.ok("site", "clone", "toko", SSH + "tim/toko.git")
    call = next(c for c in box.calls() if c.startswith("ssh "))
    assert "-F /dev/null" in call and "IdentitiesOnly=yes" in call and "IdentityAgent=none" in call and "StrictHostKeyChecking=yes" in call
    assert f"-i {box.home}/.config/macminiops/deploy/id_ed25519" in call
    info = json.loads(box.ok("deploy", "info", "toko"))["git"]
    assert info["ssh"] and info["deploy_key"] and (info["host"], info["path"]) == ("git.contoh.example", "tim/toko.git")
    box.calls(clear=True)
    box.ok("deploy", "run", "toko", "git_pull")
    assert any("/deploy/id_ed25519" in c for c in box.calls() if c.startswith("ssh "))


def test_key_is_made_once_private_and_never_printed(box):
    pub = box.ok("deploy", "key", "--create").splitlines()[-1]
    f = box.home / ".config/macminiops/deploy/id_ed25519"
    secret = f.read_bytes()
    assert pub.startswith("ssh-ed25519 ") and f.stat().st_mode & 0o777 == 0o600 and f.parent.stat().st_mode & 0o777 == 0o700
    box.ok("deploy", "key", "--create")
    assert f.read_bytes() == secret
    got = json.loads(box.ok("deploy", "key", "--json"))
    assert got == {"exists": True, "key": pub, "own": False} and "PRIVATE" not in box.out
    assert not re.search(r"[A-Za-z0-9_\-]{40,}", box.out), "the panel's secret scrubber would mangle the public key"
    box.ok("deploy", "key", "--site", "toko", "--create")
    own = json.loads(box.ok("deploy", "key", "--site", "toko", "--json"))
    assert own["own"] and own["key"] != pub


def test_changed_host_key_is_refused_until_accepted_again(box):
    ready(box)
    info = json.loads(box.ok("deploy", "host", "git.contoh.example", "--json"))
    assert info["known"] and info["official"] is None
    known = (box.home / ".config/macminiops/deploy/known_hosts").read_text()
    (box.stub / "hostkey").write_text("HOST ssh-ed25519 " + "QkJCQiBrdW5jaSBsYWlu" + "\n")
    assert "berbeda dari yang Anda setujui" in box.bad("deploy", "host", "git.contoh.example", "--accept", info["fingerprint"])
    assert (box.home / ".config/macminiops/deploy/known_hosts").read_text() == known
    box.flag("keyscan-down")
    assert "tidak menjawab" in box.bad("deploy", "host", "lain.contoh.example")


@pytest.mark.parametrize(("flag", "why"), [("ssh-deny", "Tempel kunci publik MacPanel"), ("ssh-changed", "sidik jari server berbeda")])
def test_refused_private_clone_explains_what_to_do(box, flag, why):
    box.repo("tim/toko.git", LARAVEL)
    ready(box)
    before = state(box)
    box.flag(flag)
    assert why in box.bad("site", "clone", "toko", SSH + "tim/toko.git")
    assert state(box) == before
    box.flag(flag, False)
    box.ok("site", "clone", "toko", SSH + "tim/toko.git")


def test_pull_after_a_reinstall_says_what_is_missing_instead_of_blaming_the_server(box):
    box.repo("tim/toko.git", LARAVEL)
    ready(box)
    box.ok("site", "clone", "toko", SSH + "tim/toko.git")
    lost = lambda: json.loads(box.ok("deploy", "info", "toko"))["git"]["key_lost"]
    assert lost() is False
    for f in (box.home / ".config/macminiops/deploy").iterdir():
        f.unlink()
    assert lost() is True
    assert "kunci deploy belum dibuat" in box.bad("deploy", "run", "toko", "git_pull")
    box.ok("deploy", "key", "--create")
    assert lost() is True
    assert "belum diterima" in box.bad("deploy", "run", "toko", "git_pull")
    ready(box)
    assert lost() is False
    box.ok("deploy", "run", "toko", "git_pull")


def test_repository_set_up_by_hand_keeps_the_owner_key_until_moved(box):
    work = box.repo("tim/web.git", {"index.html": "x"})
    d = box.www / "web"
    box.git(box.www, "clone", "-q", work, d)
    box.git(d, "remote", "set-url", "origin", SSH + "tim/web.git")
    box.ok("site", "add", "web", d)
    assert json.loads(box.ok("deploy", "info", "web"))["git"]["deploy_key"] is False
    assert "kunci lain dipakai" in box.bad("deploy", "run", "web", "git_pull"), "the fake ssh refuses because this is not the deploy key"
    assert "belum dibuat" in box.bad("deploy", "use-key", "web", "deploy")
    ready(box)
    box.ok("deploy", "use-key", "web", "deploy")
    box.push(work, {"index.html": "y"})
    box.git(work, "push", "-q", box.stub / "repos/tim/web.git", "HEAD")
    box.ok("deploy", "run", "web", "git_pull")
    box.ok("deploy", "use-key", "web", "account")
    assert json.loads(box.ok("deploy", "info", "web"))["git"]["deploy_key"] is False


# ---------------------------------------------------------------- deleting the folder


def test_removing_a_site_keeps_its_folder_unless_asked(box):
    box.ok("site", "new", "toko")
    box.ok("site", "remove", "toko")
    assert (box.www / "toko/index.html").exists()


def test_deleted_folder_is_kept_in_backup_and_can_come_back(box):
    box.ok("site", "new", "toko", "--php", "8.3")
    (box.www / "toko/data.txt").write_text("isi")
    info = json.loads(box.ok("site", "folder", "toko"))
    assert info["ok"] and info["keep"] and info["dir"] == str(box.www / "toko") and info["kb"] > 0
    out = box.ok("site", "remove", "toko", "--delete-folder")
    assert not (box.www / "toko").exists() and not (box.sites / "toko.conf").exists()
    kept = next((box.root / "backup/replaced").iterdir())
    assert (kept / "data.txt").read_text() == "isi" and f"restore {kept.name}" in out
    assert kept.parent.stat().st_mode & 0o777 == 0o700, "the copy contains .env"
    assert kept.name in box.ok("site", "replaced", "list")
    box.ok("site", "new", "toko")
    assert "sudah ada" in box.bad("site", "replaced", "restore", kept.name)
    box.ok("site", "remove", "toko", "--delete-folder", "--permanent")
    box.ok("site", "replaced", "restore", kept.name)
    assert (box.www / "toko/data.txt").read_text() == "isi" and not kept.exists()


def test_folder_used_by_something_else_is_never_deleted(box):
    root = box.project("api")
    box.ok("site", "add", "api", root, "--php", "8.3")
    box.ok("site", "add", "api-lain", root, "--php", "8.4")
    before = state(box)
    assert json.loads(box.ok("site", "folder", "api"))["users"] == ["api-lain"]
    assert "masih dipakai api-lain;" in box.bad("site", "remove", "api", "--delete-folder")
    assert state(box) == before, "the site itself has not been removed either"
    box.ok("site", "remove", "api-lain")
    box.ok("worker", "add", "api-antre", "--dir", box.www / "api", "--cmd", "php artisan queue:work")
    assert "masih dipakai worker api-antre" in box.bad("site", "remove", "api", "--delete-folder")
    box.ok("worker", "remove", "api-antre")
    box.project("api-2")
    box.ok("worker", "add", "tetangga", "--dir", box.www / "api-2", "--cmd", "php artisan queue:work")
    box.ok("site", "remove", "api", "--delete-folder")
    assert (box.www / "api-2/artisan").exists()


@pytest.mark.parametrize("kind", ["proxy", "luar", "akar"])
def test_folder_outside_wwwroot_is_never_deleted(box, kind):
    out = box.tmp / "luar"
    out.mkdir()
    (out / "index.html").write_text("x")
    (box.www / "index.html").write_text("x")
    (box.www / "tautan").symlink_to(out)
    box.ok("site", "add", "s", {"proxy": "3000", "luar": box.www / "tautan", "akar": box.www}[kind])
    assert "folder" in box.bad("site", "remove", "s", "--delete-folder")
    assert (out / "index.html").exists() and box.www.is_dir() and (box.sites / "s.conf").exists()


def test_folder_stays_when_nginx_still_serves_it(box):
    box.ok("site", "new", "toko")
    box.flag("reload-fail")
    assert "masih utuh" in box.bad("site", "remove", "toko", "--delete-folder")
    assert (box.www / "toko/index.html").exists()


def test_app_project_worker_does_not_block_its_own_folder(box):
    box.ok("appinstall", "go", "api")
    box.ok("site", "remove", "api", "--delete-folder")
    assert not (box.www / "api").exists() and not list((box.home / "Library/LaunchAgents").glob("com.lab.worker.api*"))


# ---------------------------------------------------------------- Laravel


def env_of(d):
    return dict(ln.split("=", 1) for ln in (d / ".env").read_text().splitlines() if "=" in ln and not ln.startswith("#"))


def steps(box, site="toko"):
    return {s["id"]: s["state"] for s in json.loads(box.ok("laravel", "status", site))["steps"]}


def cloned(box, files=LARAVEL):
    box.repo("tim/toko.git", files)
    box.ok("site", "clone", "toko", HTTPS + "tim/toko.git")
    return box.www / "toko"


def test_laravel_setup_takes_a_fresh_clone_to_ready(box):
    d = cloned(box)
    assert steps(box) == {"env": "todo", "database": "todo", "composer": "todo", "key": "todo", "migrate": "wait", "storage": "todo"}
    out = box.ok("laravel", "setup", "toko")
    assert "sandi-toko" not in out and "kunci-tiruan" not in out
    env = env_of(d)
    assert (env["DB_DATABASE"], env["DB_USERNAME"], env["DB_PASSWORD"], env["APP_URL"], env["APP_KEY"]) == ("toko", "toko", "sandi-toko", "https://toko.lab", "base64:kunci-tiruan")
    assert (d / ".env").stat().st_mode & 0o777 == 0o600
    assert set(steps(box).values()) == {"done"}
    before = (d / ".env").read_bytes()
    box.calls(clear=True)
    box.ok("laravel", "setup", "toko")
    assert (d / ".env").read_bytes() == before and not [c for c in box.calls() if "key:generate" in c or "db create" in c or "composer install" in c]


def test_laravel_setup_never_changes_what_the_owner_filled_in(box):
    d = cloned(box)
    mine = "APP_KEY=base64:punya-saya\nAPP_URL=https://lain.contoh.example\nDB_CONNECTION=mysql\nDB_HOST=192.0.2.9\nDB_DATABASE=produksi\nDB_USERNAME=u\nDB_PASSWORD=p\n"
    (d / ".env").write_text(mine)
    assert steps(box)["database"] == "own" and steps(box)["migrate"] == "own"
    box.calls(clear=True)
    box.ok("laravel", "setup", "toko")
    assert (d / ".env").read_text() == mine and not (box.stub / "db").exists()
    assert not [c for c in box.calls() if "artisan migrate" in c], "that database is on another server, perhaps production"
    (d / ".env").write_text(mine.replace("192.0.2.9", "127.0.0.1"))
    box.ok("laravel", "setup", "toko")
    assert [c for c in box.calls() if "artisan migrate --force" in c], "a database on this Mac is migrated"


@pytest.mark.parametrize("fail", ["composer-fail", "migrate-fail", "fail-db-create"])
def test_laravel_setup_that_fails_can_simply_be_run_again(box, fail):
    d = cloned(box)
    box.flag(fail)
    box.bad("laravel", "setup", "toko")
    assert "Traceback" not in box.out
    box.flag(fail, False)
    box.ok("laravel", "setup", "toko")
    assert set(steps(box).values()) == {"done"} and env_of(d)["DB_DATABASE"] == "toko"


def test_laravel_setup_does_not_adopt_a_database_with_data(box):
    p = box.stub / "db/mariadb/toko"
    p.parent.mkdir(parents=True)
    p.write_text("data proyek lain")
    d = cloned(box)
    assert "bukan database kosong" in box.bad("laravel", "setup", "toko")
    assert p.read_text() == "data proyek lain" and "sandi-toko" not in (d / ".env").read_text()
    p.write_text("")
    box.ok("laravel", "setup", "toko")  # created empty by the Add site dialog: used
    assert env_of(d)["DB_DATABASE"] == "toko"


def test_laravel_setup_does_not_hand_out_a_database_that_was_not_picked(box):
    """An empty database with the name of the site is used, and its password goes into .env, which an operator can read."""
    p = box.stub / "db/mariadb/toko"
    p.parent.mkdir(parents=True)
    p.write_text("")
    d = cloned(box)
    assert "database toko (mariadb) belum dipilihkan" in box.bad("laravel", "setup", "toko", "--only-db", "mysql/toko")
    assert "sandi-toko" not in (d / ".env").read_text()
    box.ok("laravel", "setup", "toko", "--only-db", "mariadb/toko")
    assert env_of(d)["DB_DATABASE"] == "toko"


def test_laravel_setup_makes_a_new_database_for_an_operator_too(box):
    d = cloned(box)
    box.ok("laravel", "setup", "toko", "--only-db", "")
    assert env_of(d)["DB_DATABASE"] == "toko"


def test_laravel_setup_with_sqlite_needs_no_server(box):
    d = cloned(box, LARAVEL | {".env.example": "APP_KEY=\nDB_CONNECTION=sqlite\n# DB_DATABASE=laravel\n", "database/.gitignore": "*.sqlite\n"})
    box.ok("laravel", "setup", "toko")
    assert (d / "database/database.sqlite").exists() and not (box.stub / "db").exists()


def test_laravel_setup_without_an_example_file_says_so(box):
    cloned(box, {k: v for k, v in LARAVEL.items() if k != ".env.example"})
    assert "tidak ada .env maupun .env.example" in box.bad("laravel", "setup", "toko")


# ---------------------------------------------------------------- deploy steps and the PHP version of new tasks


def test_worker_restart_touches_only_this_project(box):
    for n in ("api", "api-2"):
        box.ok("site", "add", n, box.project(n), "--php", "8.3")
        box.ok("worker", "add", n + "-antre", "--dir", box.www / n, "--cmd", "php artisan queue:work")
    box.ok("worker", "add", "lepas", "--dir", box.www / "api/public", "--cmd", "php x.php")
    info = {s["id"]: s for s in json.loads(box.ok("deploy", "info", "api"))["steps"]}
    assert info["artisan_queue_restart"]["on"] and not info["workers_restart"]["on"] and "api-2" not in info["workers_restart"]["label"]
    box.calls(clear=True)
    box.ok("deploy", "run", "api", "artisan_optimize_clear,artisan_queue_restart,workers_restart")
    kicked = [c for c in box.calls() if c.startswith("launchctl kickstart")]
    assert len(kicked) == 1 and kicked[0].endswith("com.lab.worker.api-antre")
    ran = [c for c in box.calls() if "artisan " in c]
    assert "optimize:clear" in ran[0] and "queue:restart" in ran[1]


def test_queue_restart_is_not_preselected_without_a_queue_worker(box):
    box.ok("site", "add", "api", box.project("api"), "--php", "8.3")
    ids = {s["id"]: s["on"] for s in json.loads(box.ok("deploy", "info", "api"))["steps"]}
    assert ids["artisan_queue_restart"] is False and "workers_restart" not in ids


def plist(box, kind, name):
    return (box.home / f"Library/LaunchAgents/com.lab.{kind}.{name}.plist").read_text()


def test_new_php_task_follows_the_php_of_the_site_that_owns_its_folder(box):
    box.ok("site", "add", "api", box.project("api"), "--php", "8.3")
    box.project("lepas")
    assert "PHP 8.3, sama dengan situs api" in box.ok("worker", "add", "antre", "--dir", box.www / "api", "--cmd", "php artisan queue:work")
    assert "php@8.3/bin" in plist(box, "worker", "antre")
    box.ok("worker", "add", "pilih", "--dir", box.www / "api", "--cmd", "php artisan queue:work", "--php", "8.4")
    assert "php@8.4/bin" in plist(box, "worker", "pilih") and "php@8.3" not in plist(box, "worker", "pilih")
    box.ok("worker", "add", "luar", "--dir", box.www / "lepas", "--cmd", "php artisan queue:work")
    assert "php@" not in plist(box, "worker", "luar"), "outside a site's folder it stays the default CLI PHP"
    box.ok("worker", "add", "simpul", "--dir", box.www / "api", "--cmd", "sleep 5")
    assert "php@" not in plist(box, "worker", "simpul"), "other programs are not tied to one PHP version"


def test_only_folders_kept_by_a_deletion_can_be_restored_or_purged(box):
    kept = box.root / "backup/replaced"
    (kept / "panel-lama").mkdir(parents=True)  # put there by a restore, not by us
    other = box.www / "arsip-20261220-101500"
    other.mkdir()
    (other / "data.txt").write_text("x")
    for id_ in ("../../wwwroot/arsip-20261220-101500", "panel-lama", "arsip-20261220-101500", "..", ""):
        for act in ("purge", "restore"):
            assert "tidak ada di backup/replaced" in box.bad("site", "replaced", act, id_)
    assert (other / "data.txt").exists() and (kept / "panel-lama").exists()


def test_storage_link_left_broken_by_a_move_is_replaced(box):
    d = box.www / "api"
    box.ok("site", "add", "api", box.project("api"), "--php", "8.3")
    (d / "public/storage").symlink_to(box.tmp / "lama/storage/app/public")
    assert steps(box, "api")["storage"] == "todo"
    box.ok("deploy", "run", "api", "artisan_storage_link")
    assert os.readlink(d / "public/storage") == "../storage/app/public"
