"""macpanel restore: the archive counts as untrusted. Every security rule has a test that tries to break it."""

import hashlib
import io
import os
import shutil
import subprocess
import tarfile

import pytest
from labcli import restorebox as B
from labcli.setup import SetupError

ROOT = "/Users/example/MacPanel"


def entry(name, data=b"", kind=tarfile.REGTYPE, link="", mode=0o644):
    i = tarfile.TarInfo(name)
    i.type, i.linkname, i.mode, i.size = kind, link, mode, len(data) if kind == tarfile.REGTYPE else 0
    return i, data


def folder(name):
    return entry(name, kind=tarfile.DIRTYPE, mode=0o755)


def symlink(name, to):
    return entry(name, kind=tarfile.SYMTYPE, link=to)


def pack(path, entries):
    with tarfile.open(path, "w:gz") as tf:
        for i, data in entries:
            tf.addfile(i, io.BytesIO(data) if i.isfile() else None)


def seal(d):
    (d / "SHA256SUMS").unlink(missing_ok=True)
    (d / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(d.iterdir())))
    return d


def backup(tmp, entries, name="20260101-023000", **files):
    d = tmp / name
    d.mkdir()
    pack(d / "developer.tar.gz", [folder("MacPanel"), folder("MacPanel/wwwroot"), *entries])
    for n, data in files.items():
        (d / n).write_bytes(data)
    return seal(d)


def take(tmp, d, name="toko"):
    dest = tmp / "keluar" / name
    dest.mkdir(parents=True)
    return dest, B.extract(d, "MacPanel", {name: dest}, ROOT)[name]


# ---------------------------------------------------------------- integrity


def test_every_file_is_checked_and_the_damaged_one_is_named(tmp_path):
    d = backup(tmp_path, [], **{"a.txt": b"x"})
    assert set(B.verify(d)) == {"developer.tar.gz", "a.txt"}
    (d / "a.txt").write_bytes(b"diubah")
    with pytest.raises(SetupError, match=r"rusak atau tidak lengkap: a\.txt"):
        B.verify(d)
    (d / "a.txt").unlink()
    with pytest.raises(SetupError, match=r"a\.txt"):
        B.verify(d)


def test_files_missing_from_the_list_are_not_trusted(tmp_path):
    d = backup(tmp_path, [])
    (d / "config.tar.gz").write_bytes(b"disisipkan")
    with pytest.raises(SetupError, match=r"config\.tar\.gz"):
        B.verify(d, ["config.tar.gz"])


@pytest.mark.parametrize("text", [None, "", "bukan checksum\n", "0" * 64 + "  ../keluar\n"])
def test_a_missing_or_broken_checksum_list_refuses_the_backup(tmp_path, text):
    d = backup(tmp_path, [])
    (d / "SHA256SUMS").unlink()
    if text is not None:
        (d / "SHA256SUMS").write_text(text)
    with pytest.raises(SetupError):
        B.verify(d)


def test_a_link_in_place_of_a_backup_file_is_refused(tmp_path):
    d = backup(tmp_path, [], **{"a.txt": b"x"})
    (tmp_path / "lain").write_bytes(b"x")
    (d / "a.txt").unlink()
    (d / "a.txt").symlink_to(tmp_path / "lain")
    with pytest.raises(SetupError, match=r"a\.txt"):
        B.verify(d)


# ---------------------------------------------------------------- paths inside the archive


@pytest.mark.parametrize(
    "bad",
    [
        entry("/etc/jahat", b"x"),
        entry("MacPanel/../../jahat", b"x"),
        entry("MacPanel/wwwroot/toko/../../../jahat", b"x"),
        entry("Library/LaunchAgents/jahat.plist", b"x"),
        entry("MacPanel/wwwroot/toko/dev", kind=tarfile.CHRTYPE),
        entry("MacPanel/wwwroot/toko/keras", kind=tarfile.LNKTYPE, link="/etc/hosts"),
    ],
)
def test_unsafe_entries_refuse_the_whole_backup(tmp_path, bad):
    d = backup(tmp_path, [folder("MacPanel/wwwroot/toko"), bad])
    with pytest.raises(B.Unsafe):
        B.scan(d) if bad[0].type != tarfile.LNKTYPE else take(tmp_path, d)
    if bad[0].type != tarfile.LNKTYPE:
        with pytest.raises(B.Unsafe):
            take(tmp_path, d)
    assert not (tmp_path / "jahat").exists() and not (tmp_path / "keluar/jahat").exists()


def test_a_truncated_archive_is_damaged_not_a_crash(tmp_path):
    d = backup(tmp_path, [entry("MacPanel/wwwroot/toko/a", os.urandom(90_000))])
    f = d / "developer.tar.gz"
    f.write_bytes(f.read_bytes()[:40_000])
    with pytest.raises(SetupError, match="rusak"):
        B.scan(d)


@pytest.mark.parametrize("root", ["MacPanel", "kerja/panel"])
def test_macos_metadata_entries_do_not_hide_the_root_folder(tmp_path, root):
    """bsdtar writes ._MacPanel as the first member; that used to be taken for the root folder, and every real backup was refused."""
    d = tmp_path / "20260101-023000"
    d.mkdir()
    up, _, base = root.rpartition("/")
    meta = entry(f"{up}/._{base}".lstrip("/"), b"\x00\x05\x16\x07")
    pack(d / "developer.tar.gz", [meta, folder(root), entry(f"{root}/wwwroot/toko/x", b"x"), entry("._Developer", b"\x00\x05\x16\x07"), folder("Developer"), entry("Developer/y", b"y")])
    s = B.scan(seal(d))
    assert s["prefix"] == root and s["folders"]["toko"]["files"] == 1


# ---------------------------------------------------------------- extraction


def test_files_modes_and_links_inside_the_site_come_back(tmp_path):
    w = "MacPanel/wwwroot/toko"
    d = backup(
        tmp_path,
        [
            folder(w),
            entry(f"{w}/a.sh", b"isi", mode=0o4777),
            entry(f"{w}/rahasia", b"r", mode=0o000),
            entry(f"{w}/._a.sh", b"\x00\x05\x16\x07sampah"),
            entry(f"{w}/._asli", b"berkas proyek"),
            symlink(f"{w}/public/storage", f"{ROOT}/wwwroot/toko/storage/app"),
            folder(f"{w}/storage/app"),
            entry(f"{w}/keras", kind=tarfile.LNKTYPE, link=f"{w}/a.sh"),
            entry("MacPanel/wwwroot/lain/x", b"x"),
        ],
    )
    dest, r = take(tmp_path, d)
    assert r["error"] is None and r["skipped"] == []
    assert (dest / "a.sh").read_bytes() == b"isi" and (dest / "a.sh").stat().st_mode & 0o7777 == 0o755, "setuid and world-writable should be dropped"
    assert (dest / "rahasia").read_bytes() == b"r"
    assert not (dest / "._a.sh").exists() and (dest / "._asli").exists()
    assert os.readlink(dest / "public/storage") == "../storage/app" and (dest / "public/storage").is_dir()
    assert (dest / "keras").read_bytes() == b"isi" and not (dest / "x").exists()


@pytest.mark.parametrize("to", ["/etc", "../../../etc", "..", "/Users/example/MacPanel/wwwroot/tokoku/x", "/Users/example/.ssh"])
def test_links_leaving_the_site_are_not_created_and_are_named(tmp_path, to):
    d = backup(tmp_path, [symlink("MacPanel/wwwroot/toko/l", to), entry("MacPanel/wwwroot/toko/l/jahat", b"x"), entry("MacPanel/wwwroot/toko/ok", b"x")])
    dest, r = take(tmp_path, d)
    assert r["skipped"] == ["l"] and not (dest / "l").is_symlink() and (dest / "ok").exists()
    assert (dest / "l/jahat").is_file(), "a file below the name of a link must stay inside the site folder"


@pytest.mark.parametrize("order", [1, -1])
def test_chained_links_cannot_leave_the_site(tmp_path, order):
    w = "MacPanel/wwwroot/toko"
    links = [symlink(f"{w}/a/b/c/d", "../../../top"), symlink(f"{w}/a/b/c/keluar", "d/../../../..")]
    d = backup(tmp_path, [folder(f"{w}/top"), folder(f"{w}/a/b/c"), *links[::order]])
    dest, r = take(tmp_path, d)
    assert r["skipped"] == ["a/b/c/keluar"] and not os.path.lexists(dest / "a/b/c/keluar")


def test_one_site_that_cannot_be_written_does_not_stop_the_other(tmp_path):
    d = backup(tmp_path, [entry("MacPanel/wwwroot/a", b"berkas, bukan folder"), entry("MacPanel/wwwroot/b/x", b"x")])
    out = {n: tmp_path / "k" / n for n in "ab"}
    for p in out.values():
        p.mkdir(parents=True)
    r = B.extract(d, "MacPanel", out, ROOT)
    assert r["a"]["error"] and r["b"]["error"] is None and (out["b"] / "x").exists()


# ---------------------------------------------------------------- contents


def test_scan_finds_sites_folders_and_never_keeps_wordpress_passwords(tmp_path):
    d = backup(
        tmp_path,
        [
            entry("MacPanel/wwwroot/blog/wp-config.php", b"define('DB_NAME', 'blog'); define( 'DB_PASSWORD', 'rahasia-wp' );"),
            entry("MacPanel/wwwroot/blog/node_modules/x/package.json", b"{}"),
            entry("MacPanel/server/nginx/sites/blog.conf", b"server { }"),
            entry("MacPanel/server/nginx/sites/jeda.conf.disabled", b"server { }"),
            entry("MacPanel/server/tld", b"lab\n"),
        ],
    )
    s = B.scan(d)
    assert set(s["confs"]) == {"blog.conf", "jeda.conf.disabled"} and s["tld"] == "lab" and s["prefix"] == "MacPanel"
    assert s["folders"]["blog"]["marks"] == ["wp-config.php"] and "rahasia-wp" not in str(s) and '"DB_NAME": "blog"' in s["folders"]["blog"]["texts"]["wp-config.php"]


# ---------------------------------------------------------------- keys and secrets


@pytest.mark.parametrize("text", ["", "age1abc", "AGE-SECRET-KEY-1pendek", "AGE-SECRET-KEY-1" + "A" * 58 + "\nlain", "x" * 50_000])
def test_things_that_are_not_a_private_key_are_refused_without_repeating_them(text):
    with pytest.raises(SetupError) as e:
        B.check_key(text)
    assert not text or text[:30] not in str(e.value)


def test_a_whole_key_file_can_be_pasted():
    k = "AGE-SECRET-KEY-1" + "Q" * 58
    assert B.check_key(f"# created: 2026\n# public key: age1x\n{k}\n") == k + "\n"


@pytest.fixture
def age():
    exe, gen = shutil.which("age"), shutil.which("age-keygen")
    if not exe or not gen:
        pytest.skip("age is not installed")

    def new():
        text = subprocess.run([gen], capture_output=True, text=True, check=True).stdout
        return text, next(ln.split(": ")[1] for ln in text.splitlines() if "public key" in ln)

    return exe, new


@pytest.fixture
def locked(tmp_path, age, monkeypatch):
    exe, new = age
    (tmp_path / "brew/bin").mkdir(parents=True)
    (tmp_path / "brew/bin/age").symlink_to(exe)
    monkeypatch.setattr(B.setup, "PREFIX", tmp_path / "brew")
    key, pub = new()
    plain = tmp_path / "s.tar.gz"
    pack(
        plain,
        [
            entry("MacPanel/wwwroot/toko/.env", b"A=1"),
            entry("MacPanel/wwwroot/toko/app/.env.testing", b"A=2"),
            entry(".config/macminiops/projects/toko.mariadb.env", b"DB=1"),
            entry(".9router/data", b"x"),
        ],
    )
    enc = subprocess.run([exe, "-r", pub, str(plain)], capture_output=True, check=True).stdout
    plain.unlink()
    return backup(tmp_path, [], **{"secrets.tar.gz.age": enc}), key, new


def test_secrets_open_in_memory_and_only_the_needed_files_are_kept(tmp_path, locked, monkeypatch):
    d, key, _ = locked
    argv = []
    real = subprocess.Popen
    monkeypatch.setattr(B.subprocess, "Popen", lambda a, **k: argv.append(a) or real(a, **k))
    before = sorted(tmp_path.rglob("*"))
    got = B.secrets(d, key, "MacPanel")
    assert got == {"MacPanel/wwwroot/toko/.env": b"A=1", "MacPanel/wwwroot/toko/app/.env.testing": b"A=2", ".config/macminiops/projects/toko.mariadb.env": b"DB=1"}
    assert sorted(tmp_path.rglob("*")) == before, "there must be no temporary files"
    assert "SECRET" not in str(argv), "the key must not become an argument"


def test_the_wrong_key_says_so_and_a_damaged_archive_is_not_used(locked):
    d, key, new = locked
    with pytest.raises(SetupError, match="bukan pasangan backup ini"):
        B.secrets(d, new()[0], "MacPanel")
    f = d / "secrets.tar.gz.age"
    f.write_bytes(f.read_bytes()[:-20])
    with pytest.raises(SetupError, match="tidak bisa dibuka"):
        B.secrets(d, key, "MacPanel")
