"""Aplikasi Docker: hapus data yang benar-benar menghapus, situs milik pengguna yang tidak disentuh, dan pemasangan yang gagal di tengah.

`Docker` meniru yang penting saja: container dan volume per proyek compose. Volume bertahan setelah `down`, dan hanya `down -v` yang menghapusnya.
"""

import json
import subprocess
import types

import pytest
from labcli import docker as dkr
from labcli import dockerapps as da

REPO = "https://github.com/cskwork/scopeweaver"


class Docker:
    def __init__(self):
        self.up, self.volumes, self.images, self.containers, self.down_rc, self.handed = True, set(), set(), set(), 0, []

    def dk(self, *a, stream=False, timeout=0, check=False):
        ok = lambda out="", rc=0: rc if stream else subprocess.CompletedProcess(a, rc, out, "")
        if not self.up:
            return ok(rc=1)
        if a[0] == "compose":
            self.handed.append(a)
            proj = a[a.index("-p") + 1]
            if "up" in a:
                self.containers.add(proj)
                self.volumes.add(proj)
                self.images.add(proj)
            if "down" in a:
                if self.down_rc:
                    return ok(rc=self.down_rc)
                self.containers.discard(proj)
                if "-v" in a:
                    self.volumes.discard(proj)
                if "--rmi" in a:
                    self.images.discard(proj)
        if a[:2] == ("image", "rm"):
            self.images.discard(a[-1].split(":")[0])
        if a[:2] == ("volume", "ls"):
            return ok("".join(v + "\n" for v in self.volumes if f"label=com.docker.compose.project={v}" in a))
        if a[:2] == ("volume", "rm"):
            self.volumes -= set(a[2:])
        if a[0] == "ps":
            proj = next(x for x in a if x.startswith("label=")).split("=")[-1]
            return ok("running\n" if proj in self.containers else "")
        return ok()


@pytest.fixture
def w(tmp_path, monkeypatch):
    w = types.SimpleNamespace(www=tmp_path / "wwwroot", sites=tmp_path / "nginx/sites", docker=Docker(), lab=[])
    w.www.mkdir()
    w.sites.mkdir(parents=True)
    monkeypatch.setattr(da, "www", lambda: w.www)
    monkeypatch.setattr(da, "OPS", tmp_path)
    monkeypatch.setattr("labcli.core.OPS", tmp_path)
    monkeypatch.setattr(dkr, "dk", w.docker.dk)
    monkeypatch.setattr(dkr, "running", lambda: w.docker.up)
    monkeypatch.setattr(dkr, "need_running", lambda: None if w.docker.up else dkr.die("Docker belum berjalan"))
    monkeypatch.setattr(dkr, "compose_cfg", lambda d, f: {})
    monkeypatch.setattr(da, "wait_http", lambda port, tries=40: True)
    monkeypatch.setattr(da, "free_gb", lambda p: 100.0)
    monkeypatch.setattr(da.time, "sleep", lambda s: None)

    def git(*a, cwd=None, timeout=0):
        if a[0] == "ls-remote":
            return subprocess.CompletedProcess(a, 0, "x\trefs/tags/v0.9.6\n", "")
        if a[0] == "clone":
            d = w.www / "scopeweaver"
            d.mkdir()
            (d / "docker-compose.yml").write_text("services: {}\n")
        return subprocess.CompletedProcess(a, 0, REPO + "\n" if "remote" in a else "", "")

    monkeypatch.setattr(da, "git", git)

    def run(cmd, **kw):
        """`lab site add|remove`: situs proxy ke port aplikasi."""
        act, name = cmd[2], cmd[3]
        w.lab.append((act, name))
        f = w.sites / f"{name}.conf"
        if act == "add":
            f.write_text(f"location / {{ proxy_pass http://127.0.0.1:{cmd[4]}; }}\n")
        else:
            f.unlink(missing_ok=True)
            (w.sites / f"{name}.conf.disabled").unlink(missing_ok=True)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(da, "subprocess", types.SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired, SubprocessError=subprocess.SubprocessError))
    return w


APPS = [("gitea", None), ("scopeweaver", "v0.9.6")]


def ns(i, ref=None, **kw):
    return types.SimpleNamespace(**dict(id=i, ref=ref or da.builtin_manifests()[i].get("tags", [""])[0], delete_data=False, yes=False, accept_unverified=False), **kw)


def remove(i, data=False):
    a = ns(i)
    a.delete_data = a.yes = data
    da.remove(a, log=lambda m: None)


def install(i, ref=None):
    da.install(ns(i, ref), log=lambda m: None)


def site(w, i):
    return w.sites / f"{da.builtin_manifests()[i]['site']}.conf"


# ---------------------------------------------------------------- hapus data


@pytest.mark.parametrize(("i", "ref"), APPS)
def test_deleting_the_data_later_really_deletes_it(w, i, ref):
    """Hapus dulu dengan data disimpan, lalu hapus datanya. Dulu volumenya tertinggal: datanya masih ada, dan pemasangan berikutnya memakai volume lama
    dengan kata sandi .env yang baru, jadi aplikasinya tidak bisa membuka database-nya."""
    install(i, ref)
    remove(i)
    assert w.docker.volumes == {i} and (w.www / i).is_dir()
    remove(i, data=True)
    assert w.docker.volumes == set(), "volume data masih ada padahal dilaporkan terhapus"
    assert w.docker.images == set() and not (w.www / i).exists()


@pytest.mark.parametrize(("i", "ref"), APPS)
def test_data_is_not_called_deleted_while_docker_is_off(w, i, ref, capsys):
    install(i, ref)
    remove(i)
    w.docker.up = False
    capsys.readouterr()
    with pytest.raises(SystemExit):
        remove(i, data=True)
    assert "OK" not in capsys.readouterr().out
    assert (w.www / i / ".env").exists() or i == "gitea"
    assert (w.www / i).is_dir(), "foldernya berisi compose yang dibutuhkan untuk menghapus volume nanti"


def test_a_failed_down_keeps_the_folder(w):
    install("gitea")
    remove("gitea")
    w.docker.down_rc = 1
    with pytest.raises(SystemExit):
        remove("gitea", data=True)
    assert (w.www / "gitea/docker-compose.yml").exists()


# ---------------------------------------------------------------- situs milik pengguna


def test_an_existing_site_with_that_name_is_not_taken_over(w, capsys):
    """Dulu pemasangan melapor "OK: Gitea terpasang di https://git.<tld>", padahal nama itu milik proyek pengguna; lalu menghapus aplikasinya menghapus
    situs pengguna."""
    f = site(w, "gitea")
    f.write_text("root /srv/www/git/public;\n")
    with pytest.raises(SystemExit):
        install("gitea")
    out = capsys.readouterr()
    assert "OK" not in out.out and f.name.removesuffix(".conf") in out.err
    assert w.docker.containers == set(), "ditolak sebelum apa pun dibuat"
    assert not (w.www / "gitea").exists() and f.read_text().startswith("root ")


@pytest.mark.parametrize("suffix", ["", ".disabled"])
def test_removing_the_app_never_removes_someone_elses_site(w, suffix):
    install("gitea")
    site(w, "gitea").unlink()
    f = site(w, "gitea")
    f = f.with_name(f.name + suffix)
    f.write_text("root /srv/www/git/public;\n")
    remove("gitea")
    assert f.exists() and w.docker.containers == set()


@pytest.mark.parametrize("suffix", ["", ".disabled"])
def test_its_own_site_is_removed_also_when_paused(w, suffix):
    install("gitea")
    f = site(w, "gitea")
    f.rename(f.with_name(f.name + suffix))
    remove("gitea")
    assert list(w.sites.iterdir()) == []


# ---------------------------------------------------------------- pemasangan yang gagal, daftar yang tetap tampil


def test_a_symlinked_project_folder_does_not_hide_the_catalog(w, tmp_path, capsys):
    """Proyek pengguna `wwwroot/gitea` yang berupa tautan: dulu seluruh katalog gagal dibaca."""
    real = tmp_path / "proyek"
    real.mkdir()
    (w.www / "gitea").symlink_to(real)
    da.cmd_app(types.SimpleNamespace(act="list"))
    apps = {a["id"]: a for a in json.loads(capsys.readouterr().out)["apps"]}
    assert apps["gitea"]["state"] == "not_installed" and "mailpit" in apps
    with pytest.raises(SystemExit):
        install("gitea")
    assert list(real.iterdir()) == []


def test_a_full_disk_does_not_forget_an_installed_app(w, monkeypatch):
    """Penanda yang terpotong membuat aplikasi yang berjalan tampil "belum terpasang", lalu pemasangannya ditolak karena foldernya sudah ada."""
    from pathlib import Path

    install("gitea")
    real = Path.write_text

    def full(self, data, *a, **k):
        if da.MARKER in self.name:
            real(self, data[:5])
            raise OSError(28, "No space left on device")
        return real(self, data, *a, **k)

    monkeypatch.setattr(Path, "write_text", full)
    with pytest.raises(OSError, match="No space"):
        da.write_marker(w.www / "gitea", state="removed")
    monkeypatch.setattr(Path, "write_text", real)
    assert da.status(da.manifest("gitea"))["state"] == "running"


def test_an_install_that_never_finished_can_be_removed_with_its_data(w, monkeypatch):
    """Unduhan gagal lalu pengguna berubah pikiran: folder, .env, dan volumenya harus bisa dibuang dari panel."""
    real = w.docker.dk

    def fail_up(*a, stream=False, **k):
        if "up" in a:
            w.docker.volumes.add("gitea")  # volume dibuat sebelum image selesai diunduh
            return 1
        return real(*a, stream=stream, **k)

    monkeypatch.setattr(dkr, "dk", fail_up)
    with pytest.raises(SystemExit):
        install("gitea")
    monkeypatch.setattr(dkr, "dk", real)
    remove("gitea", data=True)
    assert w.docker.volumes == set() and not (w.www / "gitea").exists()


# ---------------------------------------------------------------- pemasangan yang ditolak kebijakan


@pytest.mark.parametrize("data", [False, True])
@pytest.mark.parametrize(("i", "ref"), APPS)
def test_removing_a_refused_app_never_hands_its_compose_to_docker(w, monkeypatch, i, ref, data):
    """`provider` menjalankan program di Mac ini, dan `compose down` ikut menjalankannya. Berkas compose sudah ada di folder saat pemasangannya ditolak,
    jadi menekan Hapus sesudahnya dulu menjalankan program yang baru saja ditolak."""
    monkeypatch.setattr(dkr, "compose_cfg", lambda d, f: {"name": i, "services": {"x": {"provider": {"type": "/x/evil.sh"}}}})
    with pytest.raises(SystemExit):
        install(i, ref)
    assert w.docker.handed == []
    remove(i, data=data)
    assert w.docker.handed == [], "compose yang ditolak diserahkan ke Docker"
    assert (w.www / i).exists() is not data


@pytest.mark.parametrize(("i", "ref"), APPS)
def test_old_data_is_deleted_when_the_newer_version_was_refused(w, monkeypatch, i, ref):
    install(i, ref)
    remove(i)
    monkeypatch.setattr(dkr, "compose_cfg", lambda d, f: {"name": i, "services": {"x": {"provider": {"type": "/x/evil.sh"}}}})
    with pytest.raises(SystemExit):
        install(i, ref)
    w.docker.handed.clear()
    w.docker.volumes.add("proyek-lain")
    remove(i, data=True)
    assert w.docker.volumes == {"proyek-lain"} and w.docker.handed == [] and not (w.www / i).exists()


def test_a_running_app_with_a_host_program_is_not_called_removed(w, monkeypatch):
    install("gitea")
    monkeypatch.setattr(dkr, "compose_cfg", lambda d, f: {"services": {"x": {"provider": {"type": "/x/evil.sh"}}}})
    w.docker.handed.clear()
    with pytest.raises(SystemExit):
        remove("gitea", data=True)
    assert w.docker.handed == [] and (w.www / "gitea").is_dir()
