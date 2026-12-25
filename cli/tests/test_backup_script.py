"""backup.sh dijalankan sungguhan di HOME tiruan: kunci yang tertinggal, salinan ke disk eksternal yang terputus, dan isi arsip.

Yang tiruan: `lab`, `mount`, `docker`, `rsync` (memakai rsync asli kecuali diminta putus), dan folder /Volumes (diganti folder uji di
SALINAN skrip). Tidak ada database, disk, atau backup nyata yang disentuh.
"""

import json
import os
import subprocess
import tarfile
import time
import types
import unicodedata
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "backup.sh"
pytestmark = pytest.mark.macos  # stat -f, shasum, bsdtar


class Box:
    def __init__(self, tmp):
        self.home, self.vols, self.bin = tmp / "h", tmp / "Volumes", tmp / "bin"
        self.mp = self.home / "MacPanel"
        self.cfg = self.home / ".config/macminiops"
        self.staging = self.mp / "backup/staging"
        self.lock = self.mp / "backup/.lock"
        for d in (self.cfg, self.vols, self.bin, self.staging, self.mp / "wwwroot", self.mp / "server/scripts"):
            d.mkdir(parents=True)
        self.stub("lab", 'case "$*" in "restore manifest") echo "{}";; "restore files secret") cat "$HOME/secret-list" 2>/dev/null || true;; "restore files plain") :;; *) :;; esac')
        (self.mp / "server/scripts/lab").symlink_to(self.bin / "lab")
        self.stub("docker", "exit 1")
        self.mounts()
        self.script = self.bin / "backup.sh"
        src = SCRIPT.read_text()
        assert src.count("export PATH=/opt/homebrew/bin:$PATH") == 1
        src = src.replace("export PATH=/opt/homebrew/bin:$PATH", f"export PATH={self.bin}:/usr/bin:/bin:/usr/sbin:/sbin")
        # /Volumes diganti folder uji, termasuk di pola sed (garis miring di-escape) dan di ${VAR#/Volumes/}
        esc = str(self.vols).replace("/", "\\/")
        self.script.write_text(src.replace("\\/Volumes\\/", esc + "\\/").replace("/Volumes/", f"{self.vols}/"))

    def stub(self, name, body):
        f = self.bin / name
        f.write_text(f"#!/bin/bash\n{body}\n")
        f.chmod(0o755)

    def mounts(self, *names):
        self.stub("mount", "\n".join(f"echo '/dev/disk9s1 on {self.vols / n} (apfs, local, nodev)'" for n in names) or ":")

    def disk(self, name="Arsip"):
        d = self.vols / name
        (d / "macmini-backup").mkdir(parents=True, exist_ok=True)  # dibuat saat lokasinya dipilih (backuploc.set_location)
        self.mounts(name)
        (self.cfg / "backup-dest.conf").write_text(f"BACKUP_DIR={d}\nOFFSITE_DIR=\nAGE_RECIPIENT=\n")
        return d / "macmini-backup"

    def run(self, **env):
        e = {"HOME": str(self.home), "MACPANEL_HOME": str(self.mp), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(self.home), "LANG": "en_US.UTF-8", **env}
        return subprocess.run(["/bin/bash", str(self.script)], env=e, capture_output=True, text=True, timeout=60, cwd=self.home)

    def last(self):
        return json.loads((self.cfg / "backup-last.json").read_text())

    def names(self, root=None):
        root = root or self.staging
        return sorted(p.name for p in root.iterdir() if p.name.startswith("20")) if root.is_dir() else []


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def test_box_makes_a_real_backup(box):
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(box.names()) == 1 and box.last()["ok"] is True and not box.lock.exists()


def test_a_lock_folder_without_a_pid_does_not_stop_backups_forever(box):
    """Kunci dibuat (mkdir) sebelum pid-nya ditulis. Disk penuh atau listrik padam di antaranya meninggalkan folder tanpa pid."""
    box.lock.mkdir(parents=True)
    old = time.time() - 3600
    os.utime(box.lock, (old, old))
    r = box.run()
    assert len(box.names()) == 1, f"tidak ada backup baru: {r.stdout!r} (keluar {r.returncode})"


def test_a_recycled_pid_does_not_block_the_nightly_backup(box):
    """pid di kunci basi dipakai proses lain (biasa terjadi setelah reboot): itu bukan backup yang sedang berjalan."""
    other = subprocess.Popen(["/bin/sleep", "60"])
    try:
        box.lock.mkdir(parents=True)
        (box.lock / "pid").write_text(f"{other.pid}\n")
        r = box.run()
    finally:
        other.kill()
        other.wait()
    assert len(box.names()) == 1, f"tidak ada backup baru: {r.stdout!r} (keluar {r.returncode})"


def cut_copy(box, root):
    """rsync menyalin sebagian lalu disknya hilang: skrip dimatikan, jadi tidak ada yang sempat membersihkan."""
    box.stub("rsync", 'src="${@: -2:1}"; dst="${@: -1}"; cp "$src/SHA256SUMS" "$dst/"; kill -9 $PPID; exit 1')
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode != 0
    (box.bin / "rsync").unlink()
    return root


def test_a_copy_cut_off_on_the_external_disk_is_not_listed_as_a_backup(box):
    root = box.disk()
    cut_copy(box, root)
    assert box.names(root) == [], "salinan setengah jadi tampak sebagai backup"


def test_the_next_run_after_a_cut_off_copy_is_not_skipped(box):
    """Disk dicolok lagi (BACKUP_ON_MOUNT): backup yang terputus harus diulang, bukan dianggap "backup terakhir"."""
    root = box.disk()
    cut_copy(box, root)
    r = box.run(BACKUP_ON_MOUNT="1")
    good = [n for n in box.names(root) if (root / n / "developer.tar.gz").exists()]
    assert len(good) == 1, f"tidak diulang: {r.stdout!r}"
    left = [p.name for p in root.iterdir() if p.name not in good]
    assert left == [], f"sisa salinan terputus tertinggal di disk: {left}"


@pytest.mark.parametrize(("env", "code"), [({"BACKUP_FORCE": "1"}, 6), ({"BACKUP_ON_MOUNT": "1"}, 0), ({}, 0)], ids=["manual", "disk-dicolok", "jadwal"])
def test_another_disk_with_the_same_name_never_receives_the_backup(box, env, code):
    """Lokasi backup diikat ke nama disk, dan nama seperti "Untitled" atau "NO NAME" dipakai banyak disk. Mencolok flashdisk orang lain bernama sama
    dulu langsung menulis seluruh situs dan database ke sana."""
    box.disk("Untitled")
    other = box.vols / "Untitled"
    (other / "macmini-backup").rmdir()  # disk lain: tidak pernah dipilih, jadi tidak punya folder backup
    (other / "foto.jpg").write_text("x")
    r = box.run(**env)
    assert [p.name for p in other.iterdir()] == ["foto.jpg"], "backup ditulis ke disk yang tidak pernah dipilih"
    assert r.returncode == code and box.names() == []
    if "BACKUP_ON_MOUNT" not in env:
        assert "bukan disk yang dipilih" in r.stdout and box.last()["ok"] is False


def members(box):
    with tarfile.open(box.staging / box.names()[0] / "developer.tar.gz") as tf:
        return {m.name for m in tf.getmembers()}


def test_files_that_cannot_be_read_are_reported(box):
    site = box.mp / "wwwroot/toko"
    site.mkdir()
    (site / "index.php").write_text("x")
    locked, folder = site / "rahasia.dat", site / "terkunci"
    locked.write_text("x")
    folder.mkdir()
    (folder / "isi.txt").write_text("x")
    locked.chmod(0)
    folder.chmod(0)
    try:
        r = box.run(BACKUP_FORCE="1")
    finally:
        locked.chmod(0o600)
        folder.chmod(0o700)
    assert r.returncode == 0 and "MacPanel/wwwroot/toko/index.php" in members(box), r.stdout + r.stderr
    assert "peringatan: 2 berkas" in r.stdout and "rahasia.dat" in r.stdout and "terkunci" in r.stdout, f"berkas hilang dari backup tanpa pemberitahuan: {r.stdout!r}"


@pytest.mark.parametrize("kind", ["berkas", "folder"])
def test_one_locked_file_does_not_drop_the_sites_after_it(box, kind):
    """bsdtar berhenti menelusuri di berkas pertama yang gagal dibuka. Dulu satu berkas terkunci (mis. dibuat lewat sudo, atau dari zip) membuang
    semua situs sesudahnya dari arsip, setiap malam, dan backup tetap melapor "OK"."""
    sites = [box.mp / "wwwroot" / f"situs{i}" for i in range(6)]
    for s in sites:
        (s / "a").mkdir(parents=True)
        for f in ("index.php", "a/satu.txt", "zz.txt"):
            (s / f).write_text("x")
    locked = sites[2] / ("index.php" if kind == "berkas" else "a")
    locked.chmod(0)
    try:
        r = box.run(BACKUP_FORCE="1")
    finally:
        locked.chmod(0o700)
    assert r.returncode == 0, r.stdout + r.stderr
    want = {f"MacPanel/wwwroot/situs{i}/{f}" for i in range(6) for f in ("index.php", "a/satu.txt", "zz.txt")}
    lost = want - members(box)
    assert lost == {"MacPanel/wwwroot/situs2/" + ("index.php" if kind == "berkas" else "a/satu.txt")}
    assert f"MacPanel/wwwroot/situs2/{locked.name}: Permission denied" in r.stdout and box.last()["unread"] == 1


def test_a_file_that_disappears_during_the_backup_is_not_a_problem(box):
    """Sesi dan cache situs yang hidup datang dan pergi selagi dibaca."""
    www = box.mp / "wwwroot"
    for i in range(5):
        (www / f"s{i}").mkdir()
        (www / f"s{i}/a.txt").write_text("x")
    box.stub("tar", 'rm -f "$HOME/MacPanel/wwwroot/s1/a.txt"; exec /usr/bin/tar "$@"')
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0 and "tidak terbaca" not in r.stdout, r.stdout
    assert {f"MacPanel/wwwroot/s{i}/a.txt" for i in (0, 2, 3, 4)} <= members(box)


def test_archives_restore_names_links_and_empty_folders(box, tmp_path):
    """Daftar jalur menggantikan penelusuran tar: yang tidak biasa tetap harus ikut dan bisa diekstrak."""
    d = box.mp / "wwwroot/situs aneh"
    (d / "kosong").mkdir(parents=True)
    names = ["dua kata.txt", "[id].tsx", "$x.ts", "-awal.txt", "baris\nbaru.txt", "é.txt", "@at"]
    for n in names:
        (d / n).write_text(n)
    (d / "tautan").symlink_to("[id].tsx")
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0 and "peringatan" not in r.stdout, r.stdout + r.stderr
    out = tmp_path / "keluar"
    out.mkdir()
    subprocess.run(["/usr/bin/tar", "-xzf", str(box.staging / box.names()[0] / "developer.tar.gz"), "-C", str(out)], check=True)
    got = out / "MacPanel/wwwroot/situs aneh"
    assert {unicodedata.normalize("NFC", p.name) for p in got.iterdir()} == {*names, "kosong", "tautan"}
    assert (got / "tautan").readlink() == Path("[id].tsx") and all((got / n).read_text() == n for n in names)


def test_one_unreadable_env_does_not_lose_all_secrets(box):
    www = box.mp / "wwwroot"
    for n in ("a", "b", "c"):
        (www / n).mkdir()
        (www / n / ".env").write_text("RAHASIA=1")
    (box.cfg / "backup-dest.conf").write_text("BACKUP_DIR=\nOFFSITE_DIR=\nAGE_RECIPIENT=age1tiruan\n")
    box.stub("age", "cat")
    (www / "b/.env").chmod(0)
    try:
        r = box.run(BACKUP_FORCE="1")
    finally:
        (www / "b/.env").chmod(0o600)
    assert r.returncode == 0 and "MacPanel/wwwroot/b/.env" in r.stdout, r.stdout + r.stderr
    folder = box.staging / box.names()[0]
    with tarfile.open(folder / "secrets.tar.gz.age", "r:gz") as tf:
        assert {n for n in tf.getnames() if "/._" not in n} == {"MacPanel/wwwroot/a/.env", "MacPanel/wwwroot/c/.env"}  # "._" = metadata macOS
    assert not (folder / ".secrets").exists()


@pytest.mark.parametrize("body", ["exit 1", "cat >/dev/null; exit 1", "head -c 10 >/dev/null; exit 1"])
def test_a_failed_encryption_is_announced_and_leaves_no_archive(box, body):
    (box.mp / "wwwroot/a").mkdir()
    (box.mp / "wwwroot/a/.env").write_text("RAHASIA=1")
    (box.cfg / "backup-dest.conf").write_text("BACKUP_DIR=\nOFFSITE_DIR=\nAGE_RECIPIENT=age1tiruan\n")
    box.stub("age", body)
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0 and "enkripsi rahasia gagal" in r.stdout, r.stdout + r.stderr
    names = {p.name for p in (box.staging / box.names()[0]).iterdir()}
    assert "secrets.tar.gz.age" not in names and ".secrets" not in names and "developer.tar.gz" in names


def test_a_missing_age_program_is_not_called_a_missing_key(box):
    """The key was already pasted in the panel. Saying "no key set" sends people back to a step they did correctly."""
    (box.cfg / "backup-dest.conf").write_text("BACKUP_DIR=\nOFFSITE_DIR=\nAGE_RECIPIENT=age1tiruan\n")
    r = box.run()
    assert r.returncode == 0 and "program age belum terpasang" in r.stdout and "belum diatur" not in r.stdout
    assert "secrets.tar.gz.age" not in os.listdir(box.staging / box.names()[0])


def test_a_clean_backup_gives_no_warning(box):
    import socket

    (box.mp / "wwwroot/a.txt").write_text("x")
    s = socket.socket(socket.AF_UNIX)
    os.chdir(box.mp / "wwwroot")  # jalur soket maksimal 104 huruf
    s.bind("app.sock")
    r = box.run(BACKUP_FORCE="1")
    s.close()
    assert r.returncode == 0 and "tidak terbaca" not in r.stdout, r.stdout


def test_a_committed_dist_folder_is_backed_up(box):
    """`dist` dan `.next` hanya boleh dilewati bila bisa dibangun lagi. Situs statis, template admin (public/dist), dan pustaka tersalin tidak punya sumbernya."""
    www = box.mp / "wwwroot"
    for f in ("statis/dist/index.html", "toko/public/dist/app.css", "toko/public/plugins/x/dist/x.js", "vite/dist/a.js", "vite/node_modules/p/dist/p.js"):
        (www / f).parent.mkdir(parents=True, exist_ok=True)
        (www / f).write_text("x")
    (www / "vite/package.json").write_text('{"scripts": {"build": "vite build"}}')
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    got = members(box)
    for f in ("statis/dist/index.html", "toko/public/dist/app.css", "toko/public/plugins/x/dist/x.js"):
        assert f"MacPanel/wwwroot/{f}" in got, f"{f} hilang dari backup"
    assert "MacPanel/wwwroot/vite/dist/a.js" not in got and not any("node_modules" in m for m in got), "hasil build dan paket tetap dilewati"


def test_env_example_is_backed_up(box):
    site = box.mp / "wwwroot/toko"
    site.mkdir()
    (site / ".env").write_text("RAHASIA=1")
    (site / ".env.production").write_text("RAHASIA=1")
    (site / ".env.example").write_text("RAHASIA=")
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    got = members(box)
    assert "MacPanel/wwwroot/toko/.env" not in got and "MacPanel/wwwroot/toko/.env.production" not in got
    assert "MacPanel/wwwroot/toko/.env.example" in got, ".env.example hilang: tidak di arsip biasa dan tidak di arsip rahasia"


def test_deep_env_files_reach_the_encrypted_archive(box):
    """Monorepo: apps/api/.env dikecualikan dari arsip biasa, jadi harus ada di arsip rahasia."""
    deep = box.mp / "wwwroot/mono/apps/api"
    deep.mkdir(parents=True)
    (deep / ".env").write_text("RAHASIA=1")
    (box.mp / "wwwroot/mono/.env").write_text("RAHASIA=1")
    (box.cfg / "backup-dest.conf").write_text("BACKUP_DIR=\nOFFSITE_DIR=\nAGE_RECIPIENT=age1tiruan\n")
    box.stub("age", "cat")  # tiruan: isi arsip dibiarkan terbaca supaya bisa diperiksa
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    with tarfile.open(box.staging / box.names()[0] / "secrets.tar.gz.age", "r:gz") as tf:
        got = set(tf.getnames())
    assert {"MacPanel/wwwroot/mono/.env", "MacPanel/wwwroot/mono/apps/api/.env"} <= got, got


def test_a_damaged_archive_stops_the_backup(box):
    """gzip -t menilai SETIAP arsip, bukan hanya yang kebetulan urutan terakhir."""
    (box.home / ".zshrc").write_text("x")
    box.stub("tar", '/usr/bin/tar "$@"; rc=$?; for a in "$@"; do case "$a" in */developer.tar.gz) head -c 40 "$a" > "$a.x"; mv "$a.x" "$a";; esac; done; exit $rc')
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode != 0 and box.names() == [], f"arsip rusak diterima sebagai backup: {r.stdout!r}"


ENGINES = {"pgsql": ("pg_dumpall", "PostgreSQL", "postgres-all.sql.gz"), "mysql": ("mysqldump", "MySQL", "mysql-all.sql.gz"), "mariadb": ("mariadb-dump", "MariaDB", "mariadb-all.sql.gz")}


@pytest.fixture
def dbs(box):
    """Ketiga mesin terdaftar dan hidup; `lab restore manifest` tiruan mencatat --skipped seperti aslinya."""
    box.stub(
        "lab",
        f'case "$*" in "db active "*" bin") echo "{box.bin}/";; "db active "*" datadir") echo "{box.home}";; '
        '"restore manifest --skipped "*) printf \'{"skipped":["%s"]}\' "${4//,/\\",\\"}";; "restore manifest") echo "{}";; *) :;; esac',
    )
    (box.cfg / "db.env").write_text("POSTGRES_PASSWORD=uji\nMYSQL_ROOT_PASSWORD=uji\nMARIADB_ROOT_PASSWORD=uji\n")
    box.down = lambda *down: [box.stub(exe, 'echo "-- separuh"; echo "Connection refused" >&2; exit 1' if e in down else f"echo '-- dump {e}'") for e, (exe, _, _) in ENGINES.items()]
    box.down()
    (box.mp / "wwwroot/a.txt").write_text("situs")
    return box


@pytest.mark.parametrize("eng", list(ENGINES))
@pytest.mark.parametrize("force", [{}, {"BACKUP_FORCE": "1"}])
def test_a_database_that_is_off_does_not_cancel_the_backup(dbs, eng, force):
    """Mesin yang di-Stop tetap mati, jadi backup malam tidak boleh berhenti karenanya: sisanya tersimpan, mesinnya disebut dan dicatat di manifest."""
    dbs.down(eng)
    _, label, dump = ENGINES[eng]
    r = dbs.run(**force)
    assert r.returncode == 3, r.stdout + r.stderr
    (name,) = dbs.names()
    out = dbs.staging / name
    have = {p.name for p in out.iterdir()}
    assert dump not in have, "dump setengah jadi tampak seperti salinan yang bisa dipulihkan"
    assert {d for e, (_, _, d) in ENGINES.items() if e != eng} < have and "developer.tar.gz" in have
    assert dump not in (out / "SHA256SUMS").read_text() and subprocess.run(["/usr/bin/shasum", "-c", "SHA256SUMS"], cwd=out, capture_output=True).returncode == 0
    assert json.loads((out / "manifest.json").read_text())["skipped"] == [eng]
    assert dbs.last()["ok"] is True and dbs.last()["skipped"] == [eng], "penjadwal dan penyusul menganggap slot ini sudah dikerjakan"
    assert f"PERINGATAN: {label} tidak bisa di-dump" in r.stdout and "Connection refused" in r.stderr
    assert r.stdout.strip().splitlines()[-1].startswith(f"SEBAGIAN BERHASIL. Backup ini tidak memuat {label}.")
    assert not dbs.lock.exists()


def test_every_database_off_still_saves_the_sites(dbs):
    dbs.down(*ENGINES)
    assert dbs.run(BACKUP_FORCE="1").returncode == 3
    assert json.loads((dbs.staging / dbs.names()[0] / "manifest.json").read_text())["skipped"] == list(ENGINES) == dbs.last()["skipped"]


def test_a_complete_backup_is_not_marked_partial(dbs):
    r = dbs.run(BACKUP_FORCE="1")
    assert r.returncode == 0 and "SEBAGIAN" not in r.stdout and dbs.last()["skipped"] == []
    assert "skipped" not in json.loads((dbs.staging / dbs.names()[0] / "manifest.json").read_text())


def test_a_docker_app_that_is_not_in_the_backup_is_named(dbs):
    lab = dbs.bin / "lab"
    lab.write_text(lab.read_text().replace('case "$*" in ', 'case "$*" in "backup docker-missing "*) echo shop;; ', 1))
    r = dbs.run(BACKUP_FORCE="1")
    assert r.returncode == 3 and "PERINGATAN: shop (Docker) tidak bisa di-dump" in r.stdout
    assert r.stdout.strip().splitlines()[-1].startswith("SEBAGIAN BERHASIL. Backup ini tidak memuat shop (Docker).")
    assert json.loads((dbs.staging / dbs.names()[0] / "manifest.json").read_text())["skipped"] == ["docker:shop"] == dbs.last()["skipped"]


def test_docker_apps_that_cannot_be_checked_do_not_stop_the_backup(dbs):
    lab = dbs.bin / "lab"
    lab.write_text(lab.read_text().replace('case "$*" in ', 'case "$*" in "backup docker-missing "*) exit 1;; ', 1))
    r = dbs.run(BACKUP_FORCE="1")
    assert r.returncode == 0 and "database aplikasi Docker tidak bisa diperiksa" in r.stdout


def test_failed_site_files_still_fail_the_whole_backup(dbs):
    dbs.down("mysql")
    dbs.stub("tar", 'case "$*" in *developer.tar.gz*) echo "tar: Write error" >&2; exit 1;; esac; exec /usr/bin/tar "$@"')
    r = dbs.run(BACKUP_FORCE="1")
    assert r.returncode == 1 and dbs.names() == [] and "SEBAGIAN" not in r.stdout


def test_a_partial_backup_reaches_the_external_disk_whole(dbs):
    root = dbs.disk()
    dbs.down("mariadb")
    assert dbs.run(BACKUP_FORCE="1").returncode == 3
    assert json.loads((root / dbs.names(root)[0] / "manifest.json").read_text())["skipped"] == ["mariadb"]


def test_an_engine_that_cannot_be_checked_is_not_called_uninstalled(dbs):
    """`lab` yang rusak menjawab kosong. Dulu itu dibaca "belum dipasang": backup tanpa satu database pun dan tetap "OK"."""
    dbs.stub("lab", "exit 1")
    for exe, _, _ in ENGINES.values():
        (dbs.bin / exe).unlink()
    r = dbs.run(BACKUP_FORCE="1")
    assert r.returncode == 3 and dbs.last()["skipped"] == list(ENGINES) and "belum dipasang" not in r.stdout


def test_offsite_retention_keeps_the_last_copy_of_a_stopped_database(dbs):
    """KEEP=2 di disk offsite: dua yang terbaru tidak memuat MariaDB, jadi satu-satunya salinan MariaDB di sana tidak ikut dipangkas."""
    root = dbs.disk("Offsite")
    (dbs.cfg / "backup-dest.conf").write_text(f"BACKUP_DIR=\nOFFSITE_DIR={root.parent}\nAGE_RECIPIENT=\n")
    (dbs.cfg / "backup.conf").write_text("KEEP=2\n")
    for name, dumps in {"20260101-020000": ENGINES, "20260102-020000": ENGINES, "20260103-020000": ("mysql", "pgsql")}.items():
        (root / name).mkdir()
        for e in dumps:
            (root / name / ENGINES[e][2]).write_bytes(b"x")
    (root / "20260101-020000/docker-shop-postgres-1.sql.gz").write_bytes(b"x")
    dbs.down("mariadb")
    assert dbs.run(BACKUP_FORCE="1").returncode == 3
    assert dbs.names(root)[:-1] == ["20260101-020000", "20260102-020000", "20260103-020000"], "the oldest is the only one with the Docker app"
    (root / "20260103-020000/docker-shop-postgres-1.sql.gz").write_bytes(b"x")
    dbs.down()
    time.sleep(1.1)  # nama backup = detik
    assert dbs.run(BACKUP_FORCE="1").returncode == 0
    assert len(dbs.names(root)) == 3 and dbs.names(root)[0] == "20260103-020000", "MariaDB has a newer copy, the Docker app does not"


def test_a_full_disk_is_named_as_the_cause(box):
    box.stub("tar", 'case "$*" in *developer.tar.gz*) echo "tar: Write error" >&2; exit 1;; esac; exec /usr/bin/tar "$@"')
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode != 0 and "disk penuh" in r.stdout and box.names() == []


def test_copy_on_the_external_disk_is_complete_and_private(box):
    root = box.disk()
    (box.mp / "wwwroot/a.txt").write_text("x")
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    (name,) = box.names(root)
    files = [root / name, *(root / name).iterdir()]
    assert {"developer.tar.gz", "SHA256SUMS", "manifest.json"} <= {f.name for f in files}
    assert [f.name for f in files if f.stat().st_mode & 0o077] == [], "openrsync menyalin izin sumber dan mengabaikan umask"
    assert box.last()["ok"] is True and box.last()["name"] == name and [p.name for p in root.iterdir()] == [name]


@pytest.mark.parametrize(("rsync", "why"), [("exit 1", "rsync gagal"), ('/usr/bin/rsync "$@"; echo rusak >> "${@: -1}/manifest.json"', "checksum")])
def test_a_failed_copy_leaves_the_good_backups_alone(box, rsync, why):
    root = box.disk()
    good = root / "20260101-020000"
    good.mkdir(parents=True)
    (good / "SHA256SUMS").write_text("")
    box.stub("rsync", rsync)
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 4 and why in r.stdout and box.last()["ok"] is False and why in box.last()["error"]
    assert [p.name for p in root.iterdir()] == [good.name] and not box.lock.exists()


def test_an_offsite_copy_that_fails_does_not_look_like_a_backup(box):
    root = box.disk("Offsite")
    (box.cfg / "backup-dest.conf").write_text(f"BACKUP_DIR=\nOFFSITE_DIR={root.parent}\nAGE_RECIPIENT=\n")
    box.stub("rsync", '/usr/bin/rsync "$@"; echo rusak >> "${@: -1}/manifest.json"')
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0 and "PERINGATAN OFFSITE" in r.stdout and box.names(root) == [] and len(box.names()) == 1
    (box.bin / "rsync").unlink()
    (box.home / "MacPanel/backup/staging" / box.names()[0]).rename(box.home / "lama")  # cap waktu yang sama dalam satu detik
    r = box.run(BACKUP_FORCE="1")
    assert "OK offsite" in r.stdout and len(box.names(root)) == 1


def test_the_offsite_copy_never_goes_to_another_disk_with_the_same_name(box):
    root = box.disk("Untitled")
    (box.cfg / "backup-dest.conf").write_text(f"BACKUP_DIR=\nOFFSITE_DIR={root.parent}\nAGE_RECIPIENT=\n")
    root.rmdir()  # disk lain: folder yang dibuat `lab backup dest set` tidak ada di sana
    r = box.run(BACKUP_FORCE="1")
    assert "PERINGATAN OFFSITE" in r.stdout and "bernama sama" in r.stdout and list(root.parent.iterdir()) == []
    assert json.loads((box.cfg / "offsite-last.json").read_text())["ok"] is False and len(box.names()) == 1


def test_build_output_is_recognised_in_folders_with_unusual_names(box):
    """Daftar yang dilewati dibaca tar sebagai pola: tanda kurung siku di nama folder tidak boleh mengenai folder lain."""
    www = box.mp / "wwwroot"
    for d, f in (("app[1]", "dist/a.js"), ("app1", "dist/penting.html"), ("dua kata", "dist/b.js")):
        (www / d / "dist").mkdir(parents=True)
        (www / d / f).write_text("x")
    for d in ("app[1]", "dua kata"):
        (www / d / "package.json").write_text('{"scripts": {"build" : "x"}}')
    r = box.run(BACKUP_FORCE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    got = {m for m in members(box) if "/dist/" in m and "/._" not in m}
    assert got == {"MacPanel/wwwroot/app1/dist/penting.html"}


def test_no_secret_env_reaches_the_plain_archive(box):
    site = box.mp / "wwwroot/toko/apps/api"
    site.mkdir(parents=True)
    names = [".env", ".env.production", ".env.local", ".env.enc", ".env.e", ".env.bak.20260101-000000", ".env.example.local", ".env.staging"]
    for n in names:
        (site / n).write_text("RAHASIA=1")
    assert box.run(BACKUP_FORCE="1").returncode == 0
    assert [m for m in members(box) if "/.env" in m] == []


def test_what_backup_writes_can_be_browsed_restored_and_extracted(box, monkeypatch, tmp_path, capsys):
    """Arsip buatan backup.sh dibaca oleh kedua pembacanya: pemulihan situs dan penjelajah di panel. Situsnya Laravel dengan `storage:link` absolut."""
    from labcli import backup as B
    from labcli import restorebox

    site = box.mp / "wwwroot/toko"
    for d in ("public", "storage/app/public"):
        (site / d).mkdir(parents=True, exist_ok=True)
    (site / "artisan").write_text("#!php")
    (site / "storage/app/public/foto.jpg").write_text("foto")
    (site / "public/storage").symlink_to(site / "storage/app/public")
    assert box.run(BACKUP_FORCE="1").returncode == 0
    (name,) = box.names()
    folder = box.staging / name
    got = restorebox.scan(folder)
    assert got["prefix"] == "MacPanel" and "toko" in got["folders"]
    monkeypatch.setattr(B, "bk_archive", lambda n, part: folder / "developer.tar.gz")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "hasil")
    B.bk_extract(types.SimpleNamespace(name=name, part="developer", path="MacPanel/wwwroot/toko"))
    (dest,) = (tmp_path / "hasil").iterdir()
    assert (dest / "MacPanel/wwwroot/toko/public/storage/foto.jpg").read_text() == "foto"
    assert "tidak ikut" not in capsys.readouterr().out
