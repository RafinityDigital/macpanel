"""lab uninstall: data database tidak pernah dihapus tanpa salinannya di backup akhir, dan versi mesin selain bawaan ikut dilepas."""

import io
import json
import re
import time
from pathlib import Path

import pytest
import test_uninstall as tu
from labcli import uninstall as U

DUMPS = {"mysql": "mysql-all.sql.gz", "mariadb": "mariadb-all.sql.gz", "postgresql": "postgres-all.sql.gz"}


def lab_backup(env, root=None, dumps=("mysql", "mariadb", "postgresql"), **last):
    """`lab backup run` tiruan: folder bertanggal di lokasi aktif, dan catatan backup-last.json seperti cli/backup.sh."""

    def run():
        ts = time.strftime("%Y%m%d-%H%M%S")
        d = (root / "macmini-backup" if root else env.mp / "backup/staging") / ts
        d.mkdir(parents=True)
        (env.mp / "backup/.work").mkdir(exist_ok=True)  # selalu tersentuh, juga bila hasilnya di disk lain
        for e in dumps:
            (d / DUMPS[e]).write_bytes(b"dump " + e.encode())
        rec = {"ok": True, "loc": str(root) if root else "internal", "name": ts, "at": int(time.time()), **last}
        (env.home / ".config/macminiops/backup-last.json").write_text(json.dumps(rec))
        return True

    return run


def level3(env, tmp_path, backup, rec=None):
    out = io.StringIO()
    rc = U.execute(env, U.build_plan(env, 3, str(tmp_path / "out")), rec or tu.Rec(), out, lab_backup=backup)
    return rc, out.getvalue()


# ---------------------------------------------------------------- backup akhir


def test_final_backup_includes_the_dump_when_backups_go_to_another_disk(tmp_path):
    """Lokasi backup di disk eksternal: ~/MacPanel/backup hanya berisi folder kerja. Backup akhir dulu "terverifikasi" tanpa satu pun dump."""
    env = tu.make_env(tmp_path)
    rc, out = level3(env, tmp_path, lab_backup(env, root=tmp_path / "disk"))
    assert rc == 0, out
    final = next((tmp_path / "out").glob("macpanel-final-*"))
    assert [p.read_bytes() for p in final.rglob("mysql-all.sql.gz")] == [b"dump mysql"]
    assert U.verify_backup(final) and any(k.endswith("mysql-all.sql.gz") for k in json.loads((final / "MANIFEST.json").read_text())["files"])


@pytest.mark.parametrize("why", ["tanpa catatan", "gagal", "lama", "folder hilang"])
def test_an_unproven_backup_stops_before_anything_is_deleted(tmp_path, why):
    env = tu.make_env(tmp_path)
    last = env.home / ".config/macminiops/backup-last.json"
    good = lab_backup(env, **{"gagal": {"ok": False}, "lama": {"at": int(time.time()) - 7200}, "folder hilang": {"name": "20200101-000000"}}.get(why, {}))

    def run():
        good()
        if why == "tanpa catatan":
            last.unlink()

    rc, out = level3(env, tmp_path, run)
    assert rc == 1 and "backup baru" in out
    assert (env.brew / "var/mysql/data").exists() and env.mp.exists()


def test_a_database_without_its_dump_is_not_deleted(tmp_path):
    env = tu.make_env(tmp_path)
    rc, out = level3(env, tmp_path, lab_backup(env, dumps=("postgresql",)))
    assert rc == 1 and "mysql" in out and "mysql-all.sql.gz" in out
    assert (env.brew / "var/mysql/data").exists() and env.mp.exists()


def test_empty_data_folders_need_no_dump(tmp_path):
    env = tu.make_env(tmp_path)
    (env.brew / "var/mysql/data").unlink()
    assert level3(env, tmp_path, lab_backup(env, dumps=()))[0] == 0


# ---------------------------------------------------------------- database yang tidak dikelola MacPanel


def extra(env, tmp_path):
    return U.detect_extra(env.home, env.mp, env.brew, set(), tmp_path / "etc", tmp_path / "daemons", tmp_path / "libexec")


def test_a_database_macpanel_never_managed_is_left_alone(tmp_path):
    """MySQL milik pengguna sendiri, dipasang sebelum MacPanel: kata sandinya tidak ada di db.env, jadi `lab backup` melewatinya."""
    env = tu.make_env(tmp_path)
    (env.brew / "var/postgresql@17/PG_VERSION").write_text("17")
    (env.home / ".config/macminiops/db.env").write_text("# komentar\nPOSTGRES_PASSWORD='x'\nMYSQL_ROOT_PASSWORD=\n")
    d = extra(env, tmp_path)
    assert d["undumped"] == ["mysql"] and "postgresql@17" in d["db_dirs"]
    env.undumped, env.db_dirs = d["undumped"], d["db_dirs"]
    plan = U.build_plan(env, 3, str(tmp_path / "o"))
    paths = [s.get("path") for s in plan]
    assert str(env.brew / "var/mysql") not in paths and str(env.brew / "var/postgresql@17") in paths
    text = tu.show(env, 3, plan)
    assert f"{env.brew / 'var/mysql'}" in text.split("Tetap ada")[1] and "tidak ikut backup" in text.split("Tetap ada")[1]
    rc, out = level3(env, tmp_path, lab_backup(env, dumps=("postgresql",)))
    assert rc == 0 and (env.brew / "var/mysql/data").read_text() == "db", out


def test_your_own_postgresql_cluster_of_another_version_is_left_alone(tmp_path):
    """postgresql@14 milik pengguna di samping 17 milik panel. pg_dumpall hanya memuat 17, jadi berkas dumpnya ada tetapi bukan salinan klaster 14."""
    env = tu.make_env(tmp_path)
    for n in ("postgresql", "postgresql@14", "postgresql@17"):
        (env.brew / "var" / n).mkdir(parents=True, exist_ok=True)
        (env.brew / "var" / n / "PG_VERSION").write_text(n[-2:])
    (env.home / ".config/macminiops/db.env").write_text("POSTGRES_PASSWORD=x\nMYSQL_ROOT_PASSWORD=x\nMARIADB_ROOT_PASSWORD=x\n")
    d = extra(env, tmp_path)
    assert d["undumped"] == ["postgresql", "postgresql@14"]
    env.undumped, env.db_dirs = d["undumped"], d["db_dirs"]
    env.formulas.add("postgresql@14")
    env.services.add("postgresql@14")
    plan = U.build_plan(env, 3, str(tmp_path / "o"))
    assert not [s for s in plan if "postgresql@14" in json.dumps(s)], "layanan, paket, dan datanya tidak disentuh"
    assert str(env.brew / "var/postgresql@14") in tu.show(env, 3, plan).split("Tetap ada")[1]
    rc, out = level3(env, tmp_path, lab_backup(env))
    assert rc == 0 and (env.brew / "var/postgresql@14/PG_VERSION").read_text() == "14", out
    # sesudah `lab db switch pgsql 18`, klaster 18 milik panel dan ikut dump
    (env.brew / "var/postgresql@18").mkdir()
    (env.brew / "var/postgresql@18/PG_VERSION").write_text("18")
    (env.home / ".config/macminiops").mkdir(parents=True, exist_ok=True)
    (env.home / ".config/macminiops/db.env").write_text("POSTGRES_PASSWORD=x\n")
    (env.home / ".config/macminiops/db-versions.json").write_text('{"pgsql": "18"}')
    assert [x for x in extra(env, tmp_path)["undumped"] if x.startswith("postgresql")] == ["postgresql", "postgresql@14"]


def test_cloudflared_stays_while_your_own_tunnel_uses_it(tmp_path):
    """`cloudflared service install` untuk SSH dari jauh memakai paket yang sama dengan `lab public`. Mencopotnya memutus akses itu sesudah reboot."""
    env = tu.make_env(tmp_path)
    env.formulas.add("cloudflared")
    gone = lambda: any(s["op"] == "exec" and s["argv"][-1] == "cloudflared" for s in U.build_plan(env, 3, str(tmp_path / "o")))
    assert not extra(env, tmp_path)["own_tunnel"] and gone(), "hanya dipakai lab public: ikut dicopot"
    (env.home / ".cloudflared").mkdir()
    (env.home / ".cloudflared/config.yml").write_text("tunnel: rumah\n")
    env.own_tunnel = extra(env, tmp_path)["own_tunnel"]
    assert env.own_tunnel and not gone()
    assert "cloudflared" in tu.show(env, 3, U.build_plan(env, 3, str(tmp_path / "o"))).split("Tetap ada")[1]


# ---------------------------------------------------------------- versi lain


def test_other_database_versions_and_apache_are_stopped_and_removed_too(tmp_path):
    """`lab db switch` dan seri PHP baru mengganti nama paket, layanan, dan folder datanya."""
    env = tu.make_env(tmp_path)
    new = ["mysql@9.4", "postgresql@18", "mariadb@12.1", "php@8.6", "httpd"]
    for d in ("mysql-9.4", "mariadb-12.1", "mariadb", "postgresql@18", "postgresql@18.fresh-20260101-000000", "mysql-notes", "db/redis"):
        (env.brew / "var" / d).mkdir(parents=True)
    (env.home / ".config/macminiops/db.env").write_text("POSTGRES_PASSWORD=x\nMYSQL_ROOT_PASSWORD=x\nMARIADB_ROOT_PASSWORD=x\n")
    env.db_dirs = extra(env, tmp_path)["db_dirs"]
    env.services |= {*new, "caddy"}
    env.formulas |= {*new, "cloudflared", "smartmontools", "caddy"}
    argv = [s["argv"][-1] for s in U.build_plan(env, 2) if s.get("argv", [""])[1:3] == ["services", "stop"]]
    assert set(new) <= set(argv) and "caddy" not in argv
    plan = U.build_plan(env, 3, str(tmp_path / "o"))
    removed = {s["argv"][-1] for s in plan if s.get("argv", [""])[1:2] == ["uninstall"]}
    assert {*new, "cloudflared", "smartmontools"} <= removed and "caddy" not in removed
    data = {Path(s["path"]).relative_to(env.brew / "var").as_posix() for s in plan if s["op"] == "rm" and s["path"].startswith(str(env.brew / "var"))}
    assert {"mysql", "mysql-9.4", "mariadb", "mariadb-12.1", "postgresql@17", "postgresql@18", "postgresql@18.fresh-20260101-000000", "db/redis"} <= data
    assert "mysql-notes" not in data, "folder yang bukan buatan Homebrew atau MacPanel tidak disentuh"
    with pytest.raises(U.UninstallError, match="backup-dir"):
        U.build_plan(env, 3, str(env.brew / "var/mysql-9.4/x"))


def test_redis_data_is_in_the_final_backup_before_it_goes(tmp_path):
    env = tu.make_env(tmp_path)
    (env.brew / "var/db/redis").mkdir(parents=True)
    (env.brew / "var/db/redis/dump.rdb").write_bytes(b"REDIS")
    assert level3(env, tmp_path, lab_backup(env))[0] == 0
    assert not (env.brew / "var/db/redis").exists()
    assert (next((tmp_path / "out").glob("macpanel-final-*")) / "redis.tar.gz").exists()


def test_every_log_macpanel_writes_is_removed_by_level_3():
    src = "".join(p.read_text() for p in Path(U.__file__).parent.glob("*.py") if p.name != "uninstall.py")
    names = set(re.findall(r"\b(macminiops-[a-z-]+\.log|(?:mysql|mariadb|colima|9router|uptime-kuma|panel|regproxy)\.log)\b", src))
    root = {"macminiops-pf-block.log", "macminiops-fw-helper.log", "macminiops-pf-rustdesk.log"}  # /var/log, dihapus lewat sudo
    assert len(names) > 12 and names - root - {n for v in U.LOG_FILES.values() for n in v} == set()


def test_the_plan_names_other_programs_only_when_they_are_here(tmp_path, monkeypatch):
    """Rencana uninstall di Mac pengguna lain tidak menyebut program yang tidak ia kenal."""
    env = tu.make_env(tmp_path)
    monkeypatch.setattr(U, "RUSTDESK_APP", tmp_path / "RustDesk.app")
    (env.home / ".hermes").rmdir() if (env.home / ".hermes").is_dir() else None
    for level in (1, 3, 4):
        text = tu.show(env, level, []).split("Tidak disentuh:")[1]
        assert "Hermes" not in text and "RustDesk" not in text, level
    (tmp_path / "RustDesk.app").mkdir()
    (env.home / ".hermes").mkdir()
    text = tu.show(env, 1, [])
    assert "aplikasi RustDesk" in text and "Hermes: ~/.hermes" in text


# ---------------------------------------------------------------- folder kerja


def test_your_own_files_in_the_work_folder_are_left_alone(tmp_path):
    """Isi ~/MacPanel yang bukan buatan panel tidak masuk backup akhir, tetapi dulu ikut terhapus bersama foldernya."""
    env = tu.make_env(tmp_path)
    (env.mp / "proyek-lain").mkdir()
    (env.mp / "proyek-lain/kode.txt").write_text("asli")
    (env.mp / "CHANGELOG.md").write_text("catatan")
    (env.mp / ".DS_Store").write_bytes(b"x")
    env.strangers = extra(env, tmp_path)["strangers"]
    assert env.strangers == ["CHANGELOG.md", "proyek-lain"]
    kept = tu.show(env, 3, U.build_plan(env, 3, str(tmp_path / "o"))).split("Tetap ada")[1]
    assert "CHANGELOG.md, proyek-lain" in kept
    rc, out = level3(env, tmp_path, lab_backup(env))
    assert rc == 0, out
    assert (env.mp / "proyek-lain/kode.txt").read_text() == "asli" and (env.mp / "CHANGELOG.md").exists()
    assert sorted(p.name for p in env.mp.iterdir()) == [".DS_Store", "CHANGELOG.md", "proyek-lain"]


@pytest.mark.parametrize("where", ["rumah", "induk rumah", "rumah lewat tautan"])
def test_a_work_folder_that_holds_your_home_is_refused_before_anything_changes(tmp_path, where):
    """MACPANEL_HOME bebas diisi. Folder yang memuat folder rumah tidak boleh sampai ke langkah hapus."""
    env = tu.make_env(tmp_path)
    link = tmp_path / "tautan"
    link.symlink_to(env.home)
    env.mp = {"rumah": env.home, "induk rumah": env.home.parent, "rumah lewat tautan": link}[where]
    with pytest.raises(U.UninstallError, match="menolak menghapus"):
        U.build_plan(env, 3, str(tmp_path / "o"))
    with pytest.raises(U.UninstallError):
        U.guard_path(env, env.mp)
    U.build_plan(env, 1)  # tingkat 1 dan 2 tidak menghapus folder kerjanya


def test_a_linked_work_folder_says_where_the_files_stay(tmp_path):
    """~/MacPanel berupa tautan ke disk lain: yang dihapus hanya tautannya."""
    env = tu.make_env(tmp_path)
    real = tmp_path / "disk/MacPanel"
    real.parent.mkdir()
    env.mp.rename(real)
    env.mp.symlink_to(real)
    assert str(real) in tu.show(env, 3, U.build_plan(env, 3, str(tmp_path / "o"))).split("Tetap ada")[1]
    assert level3(env, tmp_path, lab_backup(env))[0] == 0
    assert not env.mp.is_symlink() and (real / "wwwroot/site1/public/index.php").exists()


def test_the_work_folder_lines_have_english(tmp_path, monkeypatch):
    """Langkah per folder hanya muncul bila ada berkas Anda sendiri, jadi tidak terlihat oleh tes rencana berbahasa Inggris yang umum."""
    monkeypatch.setattr(U, "LANG", "en")
    env = tu.make_env(tmp_path)
    env.strangers = ["CHANGELOG.md", "proyek-lain"]
    plan = U.build_plan(env, 3, str(tmp_path / "o"))
    assert [s["desc"] for s in plan if not tu.translate(s["desc"])] == []
    text = tu.show(env, 3, plan)
    assert "[delete] ~/MacPanel/server" in text and "that the panel did not create: CHANGELOG.md, proyek-lain" in text
    assert not tu.ID_WORDS.search(text), tu.ID_WORDS.search(text)
