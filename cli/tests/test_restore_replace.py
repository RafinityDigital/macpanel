"""macpanel restore apply --replace, undo, forget: the version on this Mac is always kept, a failure puts it back, and a run that dies halfway can be taken back.

The database server is a fake here; test_restoredb.py and test_restore_e2e.py do the same with real servers.
"""

import gzip
import json
import os
import signal
from types import SimpleNamespace

import pytest
from labcli import db, dbcore, deploy, restoredb, sitesrc, worker
from labcli import restoreover as O
from labcli import restoreplan as P
from labcli import restorerun as R
from labcli.setup import SetupError
from test_restore_interrupted import DUMP, Killed
from test_restorebox import backup, entry, folder, symlink
from test_restorerun import args, mac, site_files, state  # noqa: F401, F811 - fixture

NOW = b"DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=toko\nDB_USERNAME=toko\nDB_PASSWORD=sandi-sekarang\n"
SITE, DATA = "site:toko", "db:mariadb:toko"


pytestmark = pytest.mark.macos  # what a backup leaves out is copied with `cp -c`, an APFS clone


class Here:
    """This Mac: a site `toko` that is in use, its database, one worker and one cron job, and a fake server and launchd."""

    def __init__(self, box, tmp, monkeypatch):
        self.mac, self.live, self.data, self.dumps, self.fail, self.on = box, box.www / "toko", {"toko": ["baru-1", "baru-2"]}, {}, None, {("worker", "toko"), ("job", "toko")}
        self.events = []
        self.proj, self.bk = tmp / "cred/projects", tmp / "bk"
        self.proj.mkdir(parents=True)
        self.bk.mkdir()
        (self.proj / "toko.mariadb.env").write_bytes(NOW)
        for f, text in {
            "public/index.php": "sekarang",
            "public/unggahan.txt": "sesudah backup",
            ".env": NOW.decode(),
            "node_modules/a/index.js": "a",
            "dist/x.js": "hasil",
            "package.json": '{"scripts":{"build":"x"}}',
        }.items():
            (self.live / f).parent.mkdir(parents=True, exist_ok=True)
            (self.live / f).write_text(text)
        monkeypatch.setattr(sitesrc, "REPLACED", box.root / "backup/replaced")
        monkeypatch.setattr(deploy, "LOCKS", tmp / "locks")
        for m in (R, restoredb, dbcore, db):
            monkeypatch.setattr(m, "PROJ", self.proj)
        for m in (P, restoredb):
            monkeypatch.setattr(m, "exists", lambda e, n: n in self.data)
        monkeypatch.setattr(restoredb, "count_tables", lambda e, n: len(self.data[n]))
        monkeypatch.setattr(db, "dump", self.dump)
        monkeypatch.setattr(db, "scan_dump", lambda p, e: None)
        monkeypatch.setattr(db, "clean_lines", lambda p, e: iter(self.dumps[os.path.basename(p)]))
        monkeypatch.setattr(db, "refill", self.refill)
        monkeypatch.setattr(worker, "folders", lambda kind, stored=True: [(n, self.live.resolve(), "x") for k, n in sorted(self.on) if k == kind])
        monkeypatch.setattr(worker, "disable", self.disable)
        monkeypatch.setattr(worker, "enable", self.enable)
        monkeypatch.setattr(worker, "disabled_names", lambda kind: [n for k, n in (("worker", "toko"), ("job", "toko")) if k == kind and (k, n) not in self.on])

    def dump(self, name, eng):
        f = self.bk / f"{name}-{len(self.dumps)}.sql.gz"
        f.write_text("dump")
        self.dumps[f.name] = list(self.data[name])
        return f

    def refill(self, eng, name, cred, lines):
        assert cred["DB_PASSWORD"] == "sandi-sekarang", "the user and password on this Mac stay"
        self.data[name] = []
        for raw in lines:
            if isinstance(raw, str):
                self.data[name].append(raw)
            elif raw.startswith(b"CREATE TABLE"):
                self.data[name].append(raw.split(b"`")[1].decode())
                if self.fail == "sql":
                    return "ERROR 1064"
                if self.fail == "kill":
                    raise Killed
        return ""

    def disable(self, kind, n):
        self.events.append(f"-{kind}")
        self.on.discard((kind, n))

    def enable(self, kind, n):
        self.events.append(f"+{kind}")
        self.on.add((kind, n))

    def untouched(self):
        assert (self.live / "public/index.php").read_text() == "sekarang" and (self.live / "public/unggahan.txt").exists() and (self.live / "node_modules/a/index.js").exists()
        assert self.data["toko"] == ["baru-1", "baru-2"] and self.on == {("worker", "toko"), ("job", "toko")}
        assert not list(self.mac.www.glob(".pulih-*"))


@pytest.fixture
def here(mac, tmp_path, monkeypatch):  # noqa: F811
    h = Here(mac, tmp_path, monkeypatch)
    files = [*site_files(), entry("MacPanel/wwwroot/toko/package.json", b'{"scripts":{"build":"x"}}')]
    h.dir = backup(tmp_path, files, **{"mariadb-all.sql.gz": gzip.compress(DUMP)})
    return h


def run(h, **kw):
    a = dict(sites="toko", dbs="mariadb:toko", pair=["mariadb:toko=toko"], replace="toko,mariadb:toko")
    return R.apply_backup(args(h.dir, **(a | kw)))


def res(h, k):
    return state(h.dir)["results"][k]


def kept():
    return O.kept()


def undo(rid=None):
    return O.undo(SimpleNamespace(id=rid or kept()[0]["id"]))


# ---------------------------------------------------------------- what is offered


def test_what_is_here_is_offered_as_a_replacement_and_never_chosen_by_all(here, capsys):
    o = P.overlay(dict(info=P.read(here.dir)[0]))
    s, d = o["sites"][0], o["databases"][0]
    assert (s["exists"], s["blocked"], d["exists"], d["blocked"]) == (True, "", True, "")
    assert R.apply_backup(args(here.dir, sites="all", dbs="all")) == 0
    assert "Tidak ada yang perlu dipulihkan" in capsys.readouterr().out
    here.untouched()


@pytest.mark.parametrize("kw", [dict(replace=""), dict(replace="mariadb:toko"), dict(replace="toko")])
def test_without_its_name_in_replace_nothing_is_touched(here, kw):
    with pytest.raises(SetupError, match="sudah ada di Mac ini. Untuk menggantinya: --replace"):
        run(here, **kw)
    here.untouched()


def test_the_plan_says_what_would_be_replaced(here, capsys):
    assert run(here, yes=False) == 0
    out = capsys.readouterr().out
    assert "DIGANTI, versi sekarang disimpan dulu: toko, mariadb:toko" in out and "Belum ada yang diubah" in out
    here.untouched()


def why(h):
    return P.overlay(dict(info=P.read(h.dir)[0]))["sites"][0]


def test_what_cannot_be_replaced_says_why(here, monkeypatch, tmp_path):
    (here.live / "compose.yaml").write_text("services: {}")
    assert "Docker" in why(here)["blocked"] and not why(here)["exists"]
    (here.live / "compose.yaml").unlink()
    has_address(here, monkeypatch, here.mac.www / "lain")
    assert "memakai folder lain (lain)" in why(here)["blocked"]
    has_address(here, monkeypatch)
    assert why(here)["exists"]
    (here.proj / "toko.mariadb.env").unlink()
    d = P.overlay(dict(info=P.read(here.dir)[0]))["databases"][0]
    assert "di luar panel" in d["blocked"] and not d["exists"]
    here.live.rename(tmp_path / "nyata")
    here.live.symlink_to(tmp_path / "nyata")
    assert "tautan" in why(here)["blocked"]


def test_an_address_without_a_folder_in_the_backup_stays_blocked(here, monkeypatch, tmp_path):
    has_address(here, monkeypatch)
    d = backup(tmp_path, [folder("MacPanel/wwwroot"), entry("MacPanel/server/nginx/sites/api.conf", b"server { location / { proxy_pass http://127.0.0.1:3000; } }")], name="20260102-023000")
    s = P.overlay(dict(info=P.read(d)[0]))["sites"][0]
    assert "foldernya tidak ada di backup ini" in s["blocked"] and not s["exists"]


# ---------------------------------------------------------------- replacing


def test_the_version_here_is_kept_and_the_one_from_the_backup_takes_its_place(here):
    assert run(here) == 0
    assert (here.live / "public/index.php").read_text() == "<?php" and not (here.live / "public/unggahan.txt").exists()
    assert (here.live / ".env").read_bytes() == NOW and here.data["toko"] == ["satu", "dua", "tiga"]
    assert (here.live / "node_modules/a/index.js").exists() and (here.live / "dist/x.js").exists(), "a backup leaves these out, and no step makes them again"
    k = kept()[0]
    old = sitesrc.REPLACED / k["id"]
    assert (old / "public/index.php").read_text() == "sekarang" and (old / "public/unggahan.txt").exists() and (old / ".env").exists() and (old / "node_modules/a/index.js").exists()
    assert (k["name"], k["what"], k["stopped"], k["folder"], k["dbs"]) == (
        "toko",
        "before",
        False,
        True,
        [dict(name="toko", label="MariaDB 11.8" if "11.8" in k["dbs"][0]["label"] else k["dbs"][0]["label"], ok=True)],
    )
    assert here.events == ["-worker", "-job", "+worker", "+job"], "paused while files change, on again afterwards"
    assert res(here, SITE)["status"] == "ok" and res(here, DATA)["status"] == "ok"
    notes = " ".join(n["text"] for n in res(here, SITE)["notes"])
    assert ".env yang sekarang tetap dipakai" in notes and "node_modules" in notes
    assert oct((O._dir() / f"{k['id']}.json").stat().st_mode)[-3:] == "600" and "sandi" not in (O._dir() / f"{k['id']}.json").read_text()


def test_only_the_files_or_only_the_data(here):
    assert run(here, dbs="", pair=None, replace="toko") == 0
    assert (here.live / "public/index.php").read_text() == "<?php" and here.data["toko"] == ["baru-1", "baru-2"]
    assert undo() == 0
    here.untouched()
    assert run(here, sites="", replace="mariadb:toko") == 0
    assert (here.live / "public/index.php").read_text() == "sekarang" and here.data["toko"] == ["satu", "dua", "tiga"]
    assert here.events[-4:] == ["-worker", "-job", "+worker", "+job"], "the site's worker writes to that database"
    assert kept()[0]["folder"] is False and undo() == 0
    here.untouched()


def has_address(h, monkeypatch, at=None):
    monkeypatch.setattr(P, "site_exists", lambda n: True)
    monkeypatch.setattr(P, "php_now", lambda s: "")
    monkeypatch.setattr(sitesrc, "folder_of", lambda n: at if at else h.live.resolve() if h.live.is_dir() else None)


def test_it_can_be_done_again_from_the_same_backup(here, monkeypatch):
    has_address(here, monkeypatch)
    assert run(here) == 0
    s = P.overlay(state(here.dir))["sites"][0]
    assert s["done"] and s["exists"], "restored already, and can be chosen once more"
    (here.live / "public/index.php").write_text("rusak lagi")
    assert run(here) == 0
    assert (here.live / "public/index.php").read_text() == "<?php" and len(kept()) == 2


def test_a_deleted_folder_comes_back_at_its_address(here, monkeypatch):
    import shutil

    shutil.rmtree(here.live)
    here.on = set()
    has_address(here, monkeypatch)
    assert run(here, dbs="", pair=None, replace="toko") == 0
    assert (here.live / "public/index.php").read_text() == "<?php" and kept() == [], "nothing was in the way, so there is nothing to keep"


def test_env_files_of_packages_are_not_the_users(here):
    for f in ("vendor/x/.env", "node_modules/a/.env", "public/.env.lokal"):
        (here.live / f).parent.mkdir(parents=True, exist_ok=True)
        (here.live / f).write_text("A=1")
    here.dir = backup(here.dir.parent, [*site_files(), folder("MacPanel/wwwroot/toko/vendor"), folder("MacPanel/wwwroot/toko/vendor/x")], name="20260102-023000")
    assert run(here, dbs="", pair=None, replace="toko") == 0
    assert (here.live / "public/.env.lokal").exists() and not (here.live / "vendor/x/.env").exists()


def test_a_link_in_the_backup_cannot_lead_the_env_out_of_the_site(here):
    (here.live / "luar").mkdir()
    (here.live / "luar/.env").write_text("RAHASIA=1")
    here.dir = backup(here.dir.parent, [*site_files(), symlink("MacPanel/wwwroot/toko/luar", "../../../../")], name="20260102-023000")
    assert run(here, dbs="", pair=None, replace="toko") == 0
    assert not (here.live / "luar").exists() and not (here.mac.root.parent.parent / ".env").exists()


# ---------------------------------------------------------------- failure puts everything back


def boom(*a):
    raise R.Fail("composer install gagal")


@pytest.mark.parametrize("step", ["files", "env", "db", "packages", "build", "domain"])
def test_a_failing_step_puts_files_data_and_workers_back(here, monkeypatch, step):
    monkeypatch.setattr(R.Restore, "do_" + step, boom)
    assert run(here) == 1
    here.untouched()
    r = res(here, SITE)
    assert r["status"] == "fail" and r["error"] == "composer install gagal. Versi sebelumnya sudah dipasang lagi."
    assert kept() == [] and not list(sitesrc.REPLACED.glob("*"))
    late = step in ("packages", "build", "domain")
    assert res(here, DATA)["error"] == ("dibatalkan bersama situsnya" if late else "tidak diganti, karena situsnya gagal dipulihkan")


def test_data_that_cannot_be_loaded_puts_the_old_data_back(here):
    here.fail = "sql"
    assert run(here) == 1
    here.untouched()
    assert "isi database gagal dimuat: ERROR 1064" in res(here, SITE)["error"] and kept() == []


def test_a_site_that_answers_with_an_error_is_not_taken_back_by_itself(here, monkeypatch):
    """The user may want exactly these files. The result says how to go back."""
    monkeypatch.setattr(R.Restore, "do_check", lambda self, s: boom())
    assert run(here) == 0
    r = res(here, SITE)
    assert r["status"] == "todo" and "kembalikan versi sebelumnya dari halaman ini" in r["notes"][-1]["text"] and here.data["toko"] == ["satu", "dua", "tiga"]
    assert undo() == 0
    here.untouched()


def test_a_stopped_job_puts_everything_back_and_does_not_start_the_next_site(here, monkeypatch):
    def stop(self, s):
        os.kill(os.getpid(), signal.SIGTERM)
        signal.pause()

    monkeypatch.setattr(R.Restore, "do_packages", stop)
    with pytest.raises(SystemExit) as e:
        run(here)
    assert e.value.code == 128 + signal.SIGTERM
    here.untouched()
    assert res(here, SITE)["status"] == "fail" and "dihentikan sebelum selesai" in res(here, SITE)["error"] and kept() == []
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL and not P.running()


def test_after_a_failure_the_run_can_still_be_stopped(here, monkeypatch):
    """The cleanup ignores signals while it works; that must not stay so for the sites after it."""
    seen = []
    monkeypatch.setattr(R.Restore, "do_env", boom)
    monkeypatch.setattr(R.Restore, "one_task", lambda self, k: seen.append(k) or "ok")
    real = R.Restore.took_back

    def look(self, s, why=""):
        real(self, s, why)
        seen.append(signal.getsignal(signal.SIGTERM))

    monkeypatch.setattr(R.Restore, "took_back", look)
    assert run(here) == 1
    assert seen and callable(seen[0]) and seen[0] is not signal.SIG_IGN


def test_a_worker_that_does_not_stop_means_nothing_is_replaced(here, monkeypatch):
    def refuse(kind, n):
        if kind == "job":
            raise SystemExit("toko masih berjalan, belum dijeda")
        here.disable(kind, n)

    monkeypatch.setattr(worker, "disable", refuse)
    assert run(here) == 1
    here.untouched()


def test_a_worker_that_does_not_come_back_is_named(here, monkeypatch):
    def refuse(kind, n):
        if kind == "worker":
            raise SystemExit("program tidak ada")
        here.enable(kind, n)

    monkeypatch.setattr(worker, "enable", refuse)
    assert run(here) == 0
    r = res(here, SITE)
    assert r["status"] == "todo" and "Belum menyala lagi: toko" in r["notes"][-1]["text"]


# ---------------------------------------------------------------- taking it back later


def test_undo_swaps_and_can_be_repeated(here):
    assert run(here) == 0
    rid = kept()[0]["id"]
    (here.live / "public/baru.txt").write_text("ditulis pada versi backup")
    assert undo(rid) == 0
    here.untouched()
    k = kept()[0]
    assert (k["id"], k["what"], k["stopped"]) == (rid, "backup", False)
    assert undo(rid) == 0
    assert (here.live / "public/baru.txt").exists() and here.data["toko"] == ["satu", "dua", "tiga"] and kept()[0]["what"] == "before"


def test_undo_refuses_when_its_dump_is_gone_before_touching_anything(here):
    assert run(here) == 0
    for f in here.bk.iterdir():
        f.unlink()
    assert kept()[0]["dbs"][0]["ok"] is False
    with pytest.raises(SetupError, match="sudah dihapus dari backup/db; tidak ada yang diubah"):
        undo()
    assert (here.live / "public/index.php").read_text() == "<?php" and here.data["toko"] == ["satu", "dua", "tiga"]


def test_a_failing_undo_leaves_the_version_in_use(here, monkeypatch):
    assert run(here) == 0

    def refuse(live, box):
        raise SetupError("disk penuh")

    monkeypatch.setattr(O, "swap", refuse)
    with pytest.raises(SetupError, match="disk penuh"):
        undo()
    assert here.data["toko"] == ["satu", "dua", "tiga"] and here.on == {("worker", "toko"), ("job", "toko")}


@pytest.mark.parametrize("where", ["data", "packages", "files"])
def test_a_run_that_was_killed_is_listed_and_can_be_taken_back(here, monkeypatch, where):
    """Power cut: no cleanup ran. The record was written before anything changed."""

    def die(*a, **k):
        raise Killed

    with monkeypatch.context() as m:
        m.setattr(O.Over, "_back", die)
        if where == "data":
            here.fail = "kill"
            m.setattr(restoredb, "put_back", die)
        elif where == "packages":
            m.setattr(R.Restore, "do_packages", die)
        else:
            m.setattr(R.Restore, "place", die)
        with pytest.raises(Killed):
            run(here)
    here.fail = None
    assert here.on == set() and not P.running()
    k = kept()[0]
    assert k["stopped"] and k["folder"]
    assert undo() == 0
    here.untouched()
    assert not kept() or kept()[0]["stopped"] is False


@pytest.mark.parametrize("at", [0, 1])
def test_a_swap_that_was_cut_off_is_put_right_first(here, monkeypatch, at):
    assert run(here, dbs="", pair=None, replace="toko") == 0
    n, real = [0], sitesrc.move

    def cut(a, b):
        if n[0] == at:
            raise Killed
        n[0] += 1
        real(a, b)

    with monkeypatch.context() as m:
        m.setattr(sitesrc, "move", cut)
        with pytest.raises(Killed):
            undo()
    while not (here.live / "public/unggahan.txt").exists():
        undo()
    here.untouched()
    box = sitesrc.REPLACED / kept()[0]["id"]
    assert not list(sitesrc.REPLACED.glob("*.tukar")) and box.is_dir()
    box.rename(f"{box}.tukar")  # cut off right before the last rename
    assert undo() == 0 and (here.live / "public/index.php").read_text() == "<?php" and box.is_dir()


def test_forget_deletes_only_that_version(here, monkeypatch):
    has_address(here, monkeypatch)
    assert run(here) == 0 and run(here) == 0 and all(k["folder"] for k in kept())
    a, b = (k["id"] for k in kept())
    assert O.forget(SimpleNamespace(id=a)) == 0
    assert [k["id"] for k in kept()] == [b] and not (sitesrc.REPLACED / a).exists() and (sitesrc.REPLACED / b).is_dir()
    assert len(list(here.bk.iterdir())) == 2, "dumps are listed and cleaned up on their own page"
    assert (here.live / "public/index.php").exists()


@pytest.mark.parametrize("rid", ["", "../../etc", "toko", "toko.20260101-000000", "toko.20260101-000000/..", "Toko.20260101-000000"])
def test_only_a_known_kept_version_is_accepted(here, rid):
    for fn in (O.undo, O.forget):
        with pytest.raises(SetupError, match="tidak ada"):
            fn(SimpleNamespace(id=rid))


def test_kept_versions_are_not_offered_as_deleted_folders(here):
    """`macpanel site replaced` lists folders of deleted sites: putting one of these back there would only say that the folder already exists."""
    assert run(here) == 0 and sitesrc.replaced_list() == []


def test_the_list_for_the_panel_contains_them(here, monkeypatch, capsys):
    from labcli import backuploc

    monkeypatch.setattr(backuploc, "volumes", lambda: [])
    monkeypatch.setattr(backuploc, "scan_root", lambda x: [])
    monkeypatch.setattr(backuploc, "load_catalog", lambda: dict(items=[]))
    assert run(here) == 0
    capsys.readouterr()
    assert R.list_backups(None) == 0
    assert json.loads(capsys.readouterr().out)["kept"][0]["name"] == "toko"
