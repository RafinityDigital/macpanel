"""`macpanel site app`: an existing Go, Next.js, Node or Python project becomes a site. The real commands in the site sandbox; the apps, their processes and the
question who listens on a port are real as well (sitebox_lab.py: real-workers). Stand-ins: launchd, nginx, mise with its tools, and the databases."""

import json
import re

import appkit
import pytest
from appkit import ask, check, install, make, plist, port
from sitebox import Box

HARD = "spasi 'kutip' \"dua\" #pagar $HOME ${HOME} \\n garis\nbaris kedua"

pytestmark = pytest.mark.macos


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    b.flag("real-workers")
    yield b
    b.stop_workers()


@pytest.mark.parametrize("kind", ["go", "python", "node", "nextjs"])
def test_every_kind_becomes_a_site_that_answers(box, kind):
    d = make(box, "toko", kind)
    out = install(box, "toko", env={"GREETING": "selamat datang"})
    steps = [x for x in out.splitlines() if x.startswith(("== ", "OK:"))]
    assert steps == ["== paket ==", *(["== build =="] if kind != "python" else []), "== jalankan ==", "== daftarkan situs ==", "OK: toko berjalan. Buka https://toko.lab"], out
    assert "PERINGATAN" not in out, out
    assert f"proxy_pass http://127.0.0.1:{port(box, 'toko')}" in (box.sites / "toko.conf").read_text()
    code, env = ask(box, "toko")
    assert code == 200 and env["PORT"] == str(port(box, "toko")) and env["HOST"] == "127.0.0.1"
    assert (d / ".env").stat().st_mode & 0o777 == 0o600
    if kind != "nextjs":  # Next.js reads the file itself
        assert env["GREETING"] == "selamat datang" and len(env["SESSION_SECRET"]) > 30
    note = json.loads((d / ".macpanel.json").read_text())
    assert note["kind"] == kind and note["port"] == port(box, "toko") and {"build", "target", "start", "runtime", "run"} <= set(note)


def state(box):
    """What a failed installation could leave: sites, certificates, workers, databases, dumps, and running programs."""
    dumps = box.root / "backup/db"
    workers = [f.name for d in ("Library/LaunchAgents", ".config/macminiops/disabled-tasks") for f in (box.home / d).glob("*.plist")]
    return (
        sorted(p.name for p in box.sites.iterdir()),
        sorted(p.name for p in box.certs.iterdir()),
        workers,
        sorted(str(p.relative_to(box.stub)) for p in (box.stub / "db").rglob("*") if p.is_file()),
        sorted(p.name for p in dumps.iterdir()) if dumps.exists() else [],
        sorted(p.name for p in (box.stub / "launchd").glob("*.pid")),
    )


def code_of(d):
    """The files of the owner."""
    return {str(p.relative_to(d)): p.read_bytes() for p in d.rglob("*") if p.is_file() and not {".venv", "bin"} & set(p.relative_to(d).parts) and not p.name.startswith(".env")}


# ---------------------------------------------------------------- .env


@pytest.mark.parametrize("kind", ["go", "python", "node"])
def test_an_app_gets_every_value_as_it_was_typed(box, kind):
    d = make(box, "toko", kind)
    install(box, "toko", env={"GREETING": HARD, "KUNCI_LAYANAN": "ab" * 6 + "=="})
    env = ask(box, "toko")[1]
    assert env["GREETING"] == HARD and env["KUNCI_LAYANAN"] == "ab" * 6 + "=="
    assert "SDKROOT" not in env and "__PYVENV_LAUNCHER__" not in env, "what the loader itself was started with"
    text = (d / ".env").read_text()
    assert f"PORT={port(box, 'toko')}\n" in text, "the port of the example is not the one of this app"


def test_secrets_are_only_in_env(box):
    make(box, "toko", "node", **{"package.json": appkit.NODE.replace("echo dibangun", "env")})
    out = install(box, "toko", env={"GREETING": "x", "API_TOKEN": "cd" * 6}, db="mariadb")
    d = box.www / "toko"
    made = next(x.split("=", 1)[1] for x in (d / ".env").read_text().splitlines() if x.startswith("SESSION_SECRET="))
    for secret in ("cd" * 6, made, "sandi-toko"):
        assert secret in str(ask(box, "toko")[1]), "the app itself has it"
        assert secret not in out, "a build that prints its environment"
        assert secret not in "\n".join(box.calls()), "arguments of commands"
        assert secret.encode() not in (box.home / "Library/LaunchAgents/com.lab.worker.toko.plist").read_bytes(), "every user of this Mac can read that"
        assert secret not in (d / ".macpanel.json").read_text()
    assert "API_TOKEN=***" in out and "GREETING=x" in out


def test_an_env_that_is_there_stays(box):
    d = make(box, "toko", "node", **{".env": "GREETING=lama\n"})
    out = install(box, "toko", env={"GREETING": "baru", "TAMBAHAN": "a b"})
    assert (d / ".env").read_text() == "GREETING=lama\nTAMBAHAN='a b'\n"
    assert "tidak diubah: GREETING" in out and "baru" not in out
    assert [p.read_text() for p in d.glob(".env.bak.*")] == ["GREETING=lama\n"]
    assert (d / ".env").stat().st_mode & 0o777 == 0o600 and ask(box, "toko")[1]["GREETING"] == "lama"


def test_a_secret_from_the_example_is_replaced(box):
    make(box, "toko", "node", env="JWT_SECRET=rahasia-contoh\nSTRIPE_SECRET=isi-sendiri\n")
    install(box, "toko", env={"JWT_SECRET": "rahasia-contoh", "STRIPE_SECRET": "isi-sendiri"})
    env = ask(box, "toko")[1]
    assert env["JWT_SECRET"] != "rahasia-contoh" and len(env["JWT_SECRET"]) > 30, "everybody can read the example"
    assert env["STRIPE_SECRET"] == "isi-sendiri", "nobody can make up the key of an outside service"


def test_an_app_without_example_gets_no_env(box):
    d = make(box, "toko", "node", env="")
    install(box, "toko")
    assert not (d / ".env").exists() and ask(box, "toko")[0] == 200


# ---------------------------------------------------------------- database


DB = "DB_HOST=localhost\nDB_PORT=3306\nDB_NAME=contoh\nDB_USER=root\nDB_PASSWORD=\nDATABASE_URL=mysql://root:x@localhost:3306/contoh?pool=5\nANALYTICS_DATABASE_URL=\n"


def test_a_new_database_is_filled_in(box):
    d = make(box, "toko", "node", env=DB)
    assert "database toko (mysql) dibuat" in install(box, "toko", db="mysql")
    env = ask(box, "toko")[1]
    assert {k: env[k] for k in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")} == dict(DB_HOST="127.0.0.1", DB_PORT="3307", DB_NAME="toko", DB_USER="toko", DB_PASSWORD="sandi-toko")
    assert env["DATABASE_URL"] == "mysql://toko:sandi-toko@127.0.0.1:3307/toko?pool=5" and env["ANALYTICS_DATABASE_URL"] == ""
    assert not list(d.glob(".env.bak.*")), "there was no file of the owner to keep"


def test_a_database_that_was_filled_in_is_not_replaced(box):
    d = make(box, "toko", "node", env=DB, **{".env": "DB_HOST=db.contoh.example\nDB_NAME=produksi\n"})
    before = state(box)
    out = install(box, "toko", code=1, db="mariadb")
    assert "database sudah diisi di .env (DB_HOST, DB_NAME)" in out and "produksi" not in out
    assert (d / ".env").read_text() == "DB_HOST=db.contoh.example\nDB_NAME=produksi\n" and state(box) == before


@pytest.mark.parametrize("own", [None, "GREETING=lama\nDB_NAME=\n"])
def test_a_new_database_goes_away_with_its_lines(box, own):
    d = make(box, "toko", "node", env=DB, **({".env": own} if own else {}))
    (d / "code").write_text("500")
    before = state(box)
    install(box, "toko", code=1, db="mariadb")
    assert state(box) == before
    text = (d / ".env").read_text()
    assert "sandi-toko" not in text and (text == own if own else "DB_NAME=contoh\n" in text)
    (d / "code").unlink()
    install(box, "toko", db="mariadb")
    assert ask(box, "toko")[1]["DB_NAME"] == "toko"


def test_a_database_that_got_tables_stays(box):
    d = make(box, "toko", "node", env=DB)
    (d / "serve.py").write_text(f"open({str(box.stub / 'db/mariadb/toko')!r}, 'w').write('tabel')\n" + appkit.SERVE)
    (d / "code").write_text("500")
    out = install(box, "toko", code=1, db="mariadb")
    assert "database toko sudah berisi tabel, jadi tidak dihapus" in out
    assert (box.stub / "db/mariadb/toko").read_text() == "tabel" and "DB_NAME=toko" in (d / ".env").read_text()


# ---------------------------------------------------------------- a step that fails


def test_code_and_env_stay_when_a_step_fails_and_it_can_be_tried_again(box):
    d = make(box, "toko", "node")
    code, before = code_of(d), state(box)
    for flag, text in (("build-fail", "langkah paket gagal"), ("fail-worker-add", "launchctl gagal"), ("nginx-t-fail", "tambah situs gagal"), ("reload-fail", "tambah situs gagal")):
        box.flag(flag)
        out = install(box, "toko", code=1, env={"GREETING": "tetap"})
        assert text in out and "Kode dan .env tetap ada" in out, out
        assert state(box) == before and code_of(d) == code and "GREETING=tetap" in (d / ".env").read_text(), flag
        box.flag(flag, False)
    install(box, "toko")
    assert ask(box, "toko")[1]["GREETING"] == "tetap"


def test_an_answer_of_500_shows_the_log_without_secrets(box):
    d = make(box, "toko", "node", env="GREETING=\nAPI_TOKEN=\nDATABASE_URL=\n")
    (d / "serve.py").write_text('import os\nfor i in range(30): print("baris", i)\nprint(os.environ["API_TOKEN"], os.environ["DATABASE_URL"], "sandi=ef" + "ef" * 5)\n' + appkit.SERVE)
    (d / "code").write_text("503")
    before = state(box)
    out = install(box, "toko", code=1, env={"GREETING": "terlihat", "API_TOKEN": "cd" * 6, "DATABASE_URL": "postgres://u:" + "ef" * 6 + "@db.contoh.example/x"})
    assert "aplikasi ini menjawab HTTP 503" in out and "== 20 baris terakhir log aplikasi ==" in out
    assert "*** *** sandi=***" in out and "terlihat" in out and "cd" * 6 not in out and "ef" * 6 not in out
    assert "baris 29" in out and "baris 5\n" not in out
    assert state(box) == before


@pytest.mark.parametrize("code", ["404", "401", "302"])
def test_every_answer_below_500_counts(box, code):
    d = make(box, "toko", "node")
    (d / "code").write_text(code)
    assert f"aplikasi menjawab HTTP {code}" in install(box, "toko")


def test_an_app_that_ends_at_once_is_named(box):
    d = make(box, "toko", "node", **{"serve.py": "raise SystemExit('tidak ada berkas pengaturan')\n"})
    before = state(box)
    out = install(box, "toko", code=1)
    assert "berhenti sendiri setiap kali dijalankan (kode 1)" in out and "tidak ada berkas pengaturan" in out
    assert state(box) == before and d.exists()


# ---------------------------------------------------------------- whose answer is it


def test_another_port_is_named(box):
    other = appkit.free()
    make(box, "toko", "node", **{"serve.py": appkit.SERVE.replace('int(os.environ["PORT"])', str(other))})
    before = state(box)
    out = install(box, "toko", code=1)
    assert f"mendengar di port {other}, bukan di port yang diberikan" in out and state(box) == before
    install(box, "toko", port=other)
    assert ask(box, "toko")[0] == 200


def test_the_answer_of_another_program_does_not_count(box):
    """The app starts a server that leaves its family (pm2, a daemon). It answers on the right port, but launchd does not hold it."""
    away = "import os, sys\nif os.fork(): \n    import time; time.sleep(60)\nos.setsid()\nif os.fork(): os._exit(0)\n"
    d = make(box, "toko", "node", **{"serve.py": away + appkit.SERVE + "\n"})
    (d / "serve.py").write_text((d / "serve.py").read_text().replace('print("mulai"', f'open({str(box.stub / "lepas")!r}, "w").write(str(os.getpid()))\nprint("mulai"'))
    before = state(box)
    try:
        out = install(box, "toko", code=1)
        assert "dijawab program lain" in out and "bukan aplikasi ini" in out and state(box) == before
    finally:
        import os
        import signal

        os.kill(int((box.stub / "lepas").read_text()), signal.SIGKILL)


def test_a_port_in_use_is_refused_before_anything_is_made(box):
    import socket

    d = make(box, "toko", "node")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert "sedang dipakai" in install(box, "toko", code=1, port=s.getsockname()[1])
    assert not (d / ".env").exists() and state(box)[0] == []


def test_a_port_that_another_command_has_chosen_is_refused(box):
    """Its app opens the port only minutes later, after the packages and the build."""
    import fcntl

    make(box, "toko", "node")
    p = appkit.free()
    locks = box.home / ".config/macminiops/ports"
    locks.mkdir(parents=True)
    with (locks / str(p)).open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert f"port {p} sedang dipakai" in install(box, "toko", code=1, port=p)
    install(box, "toko", port=p)


def test_a_silent_nginx_is_a_warning(box):
    make(box, "toko", "node")
    box.flag("nginx-down")
    assert "PERINGATAN: aplikasinya berjalan, tetapi https://toko.lab belum menjawab" in install(box, "toko")


# ---------------------------------------------------------------- what is asked


def test_a_command_for_a_shell_is_refused(box):
    d = make(box, "toko", "node")
    for text in ("npm run a && npm start", "node a.js | tee log", "npm start; rm x", "node $FILE", "npm start &", "node `x`"):
        for field in ("run", "build"):
            assert "dijalankan tanpa shell" in install(box, "toko", code=1, **{field: text})
    assert "Isi di .env" in install(box, "toko", code=1, run="PORT=3000 npm start")
    assert not (d / ".env").exists() and state(box)[0] == [], "refused before anything is touched"


def test_nonsense_on_stdin_is_misuse_and_is_not_repeated(box):
    make(box, "toko", "node")
    for want in ({"db": "oracle"}, {"env": {"A B": "ab" * 6}}, {"env": {"A": 5}}, {"env": {"A": "ab" * 6 + "\0"}}, {"port": 80}, {"kind": "ruby"}, {"asing": 1}):
        assert "ab" * 6 not in install(box, "toko", code=2, **want), want
    for text in ("[]", "{", '"x"'):
        assert box.lab("site", "app", "toko", "--folder", "toko", stdin=text) == 2, text


def test_the_folder_can_have_another_name(box):
    d = make(box, "tim/API_v2", "go", **{"cmd/api/main.go": "package main\n\nfunc main() { http.ListenAndServe(addr, nil) }\n", "cmd/api/serve.py": appkit.SERVE.replace("mulai", "api")})
    (d / "main.go").unlink()
    (d / "cmd/alat").mkdir()
    (d / "cmd/alat/main.go").write_text("package main\n\nfunc main() {}\n")
    assert check(box, "tim/API_v2")["targets"] == ["./cmd/api", "./cmd/alat"]
    install(box, "toko", "tim/API_v2", target="./cmd/api", run="", build="")
    assert ask(box, "toko")[0] == 200 and plist(box, "toko")["LabApp"]["build"] == "go build -o bin/app ./cmd/api"
    assert json.loads(box.ok("deploy", "info", "toko"))["dir"] == str(d)
    assert check(box, "tim/API_v2")["why"] == "taken"
    assert "sudah dipakai situs toko" in install(box, "lain", "tim/API_v2", code=1)
    box.ok("site", "remove", "toko")
    assert state(box)[2] == [] and state(box)[5] == [], "the app stops with its site"
    assert (d / "cmd/api/main.go").exists()


# ---------------------------------------------------------------- the check itself, with answers of lsof and ps as macOS gives them

LSOF = "p100\ncbash\np101\ncnode\nf23\nn{own}:4001\np900\ncnginx\nf7\nn*:443\nf8\nn[::1]:8444\n"


def checked(monkeypatch, lsof, code=200, ps="  100     1\n  101   100\n  900     1\n", runs="1"):
    import subprocess

    from labcli import appsetup, worker

    clock = iter(range(0, 10000))
    monkeypatch.setattr(appsetup.time, "sleep", lambda s: None)
    monkeypatch.setattr(appsetup.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(worker, "info", lambda kind, n: ("jalan", "100", "1", runs))
    monkeypatch.setattr(appsetup, "ask", lambda port, host: code)
    monkeypatch.setattr(appsetup, "sh", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, ps if cmd[0] == "/bin/ps" else lsof, ""))
    return appsetup.wait_for({"name": "toko", "port": 4001})


@pytest.mark.parametrize(("own", "wide"), [("127.0.0.1", False), ("*", True), ("192.168.1.5", True), ("127.0.0.1:4001\nf24\nn[::1]", False), ("127.0.0.1:4001\nf24\nn*", True)])
def test_listening_on_every_network_is_seen(monkeypatch, own, wide):
    assert checked(monkeypatch, LSOF.format(own=own)) == (200, wide)


@pytest.mark.parametrize(
    ("lsof", "more", "text"),
    [
        (LSOF.format(own="[::1]"), {}, "hanya mendengar di [::1]"),
        ("p900\ncpython3\nn127.0.0.1:4001\n", {}, "port 4001 dijawab program lain (python3)"),
        (LSOF.format(own="127.0.0.1").replace("4001", "3000"), {}, "mendengar di port 3000, bukan"),
        (LSOF.format(own="127.0.0.1"), {"code": 502}, "menjawab HTTP 502"),
        (LSOF.format(own="127.0.0.1"), {"code": None}, "tidak menjawab HTTP"),
        ("p900\ncnginx\nn*:443\n", {"runs": "3"}, "berhenti sendiri"),
        ("p900\ncnginx\nn*:443\n", {}, "tidak membuka port 4001 dalam 60 detik"),
    ],
)
def test_every_way_of_not_running_has_its_text(monkeypatch, lsof, more, text):
    from labcli import appsetup

    with pytest.raises(appsetup.Failed, match=re.escape(text)):
        checked(monkeypatch, lsof, **more)


def test_the_warning_reaches_the_owner(box):
    """What lsof says of an app on every network, without opening one here: macOS could ask the owner of this Mac about it."""
    d = make(box, "toko", "node")
    (box.stub / "bin/lsof").write_text("#!/bin/bash\n/usr/sbin/lsof \"$@\" | sed 's/^n127\\.0\\.0\\.1:/n*:/'\n")
    (box.stub / "bin/lsof").chmod(0o755)
    assert "PERINGATAN: aplikasi ini mendengar di semua jaringan" in install(box, "toko") and d.exists()
