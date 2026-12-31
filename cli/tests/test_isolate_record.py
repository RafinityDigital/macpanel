"""The record of the isolated sites, what is made of the log of macOS, and the box in front of tasks and deploys. The rules themselves: test_isolatebox.py."""

import json
import subprocess
from pathlib import Path

import pytest
from labcli import core, isolate, isolatebox, isolatelog, isolaterec, isolaterun, launchd, taskhist

pytestmark = pytest.mark.macos


@pytest.fixture
def top(tmp_path, monkeypatch):
    root = tmp_path / "MacPanel"
    for m, k, v in (
        (core, "HOME", tmp_path),
        (core, "ROOT", root),
        (core, "APPS_DIR", root / "wwwroot"),
        (isolaterec, "DIR", root / "server/isolate"),
        (isolatebox, "RUN", tmp_path / "r"),
        (taskhist, "RUNNER", tmp_path / ".config/macminiops/taskrun.sh"),
    ):
        monkeypatch.setattr(m, k, v)
    (root / "wwwroot/toko/app").mkdir(parents=True)
    (root / "wwwroot/toko-lain").mkdir()
    return tmp_path


def isolated(name="toko", **kw):
    return isolaterec.update(name, on=True, dir=str((core.APPS_DIR / name).resolve()), **kw)


# ---------------------------------------------------------------- the record


def test_without_a_record_no_site_is_isolated(top):
    assert isolaterec.names() == [] and isolaterec.of("toko") is None and isolaterec.owner(core.APPS_DIR / "toko") is None


def test_a_site_owns_its_folder_and_what_is_in_it(top):
    isolated()
    assert isolaterec.owner(core.APPS_DIR / "toko") == isolaterec.owner(core.APPS_DIR / "toko/app") == "toko"
    assert isolaterec.owner(core.APPS_DIR / "toko-lain") is None and isolaterec.owner(core.APPS_DIR) is None
    isolaterec.update("toko", on=False)
    assert isolaterec.owner(core.APPS_DIR / "toko") is None and isolaterec.of("toko") is None


def test_the_record_is_for_this_account_only(top):
    isolated()
    assert isolaterec.file().stat().st_mode & 0o777 == 0o600 and isolaterec.DIR.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        "[]",
        '{"version": 2, "sites": {}}',
        '{"version": 1}',
        '{"version": 1, "sites": {"toko": {}}}',
        '{"version": 1, "sites": {"../x": {"on": true}}}',
        '{"version": 1, "sites": {"toko": {"on": "ya"}}}',
        '{"version": 1, "sites": {"toko": {"on": true, "allow": [{"kind": "semua", "what": "/"}]}}}',
        '{"version": 1, "sites": {"toko": {"on": true, "trial_until": "nanti"}}}',
    ],
)
def test_a_damaged_record_never_means_not_isolated(top, text):
    isolaterec.DIR.mkdir(parents=True)
    isolaterec.file().write_text(text)
    for ask in (isolaterec.names, lambda: isolaterec.of("toko"), lambda: isolaterec.owner(core.APPS_DIR / "toko")):
        with pytest.raises(isolaterec.Damaged):
            ask()
    p = {"WorkingDirectory": str(core.APPS_DIR / "toko"), "ProgramArguments": ["/bin/echo"]}
    for start in (lambda: taskhist.wrapped("worker", "toko", p), lambda: isolaterun.guarded(core.APPS_DIR / "toko", ["x"], {})):
        with pytest.raises(SystemExit):
            start()


def test_a_trial_ends_by_itself():
    assert isolaterec.on_trial({"trial_until": 100}, now=99) and not isolaterec.on_trial({"trial_until": 100}, now=100) and not isolaterec.on_trial({})


# ---------------------------------------------------------------- in front of a task


def test_a_task_of_an_isolated_site_goes_into_its_box_and_reads_as_before(top):
    p = {"WorkingDirectory": str(core.APPS_DIR / "toko/app"), "ProgramArguments": ["/usr/bin/php", "artisan", "queue:work", "-v"], "StandardOutPath": "/x.log"}
    bare = taskhist.wrapped("worker", "antrean", p)["ProgramArguments"]
    isolated()
    now = taskhist.wrapped("worker", "antrean", p)
    assert now["ProgramArguments"][:4] == bare[:4] and now["ProgramArguments"][4:10] == ["/usr/bin/env", f"MACPANEL_HOME={core.ROOT}", core.LABBIN, "isolate", "_exec", "toko"]
    assert launchd.unwrapped(now)["ProgramArguments"] == p["ProgramArguments"], "the panel shows and edits the command that the owner wrote"
    assert launchd.unwrapped({"ProgramArguments": bare})["ProgramArguments"] == p["ProgramArguments"]


def test_the_values_of_dotenv_are_read_before_the_box(top):
    """The program that reads .env is in the folder of the panel, which is closed inside."""
    isolated()
    p = {"WorkingDirectory": str(core.APPS_DIR / "toko"), "ProgramArguments": ["bin/app"], taskhist.APP: {"dotenv": True}}
    argv = taskhist.wrapped("worker", "toko", p)["ProgramArguments"]
    assert argv[7:10] == ["isolate", "_exec", "toko"] and argv[10] == taskhist.PYTHON and argv[12].endswith("/appenv.py")
    assert launchd.plain({"ProgramArguments": argv})["ProgramArguments"] == ["bin/app"]


def test_other_tasks_stay_as_they_are(top):
    isolated()
    for p in ({"WorkingDirectory": str(core.APPS_DIR / "toko-lain")}, {"WorkingDirectory": str(core.APPS_DIR)}, {"WorkingDirectory": str(core.APPS_DIR / "toko"), "LabType": "url"}, {}):
        assert "isolate" not in taskhist.wrapped("job", "x", {**p, "ProgramArguments": ["/bin/echo", "isolate-bukan"]})["ProgramArguments"]


# ---------------------------------------------------------------- in front of a deploy


def test_a_deploy_of_an_isolated_site_runs_in_a_box_without_the_agent_of_ssh(top):
    argv, env = isolaterun.guarded(core.APPS_DIR / "toko", ["composer", "install"], {"PATH": "/bin", "SSH_AUTH_SOCK": "/x"})
    assert argv == ["composer", "install"] and env == {"PATH": "/bin", "SSH_AUTH_SOCK": "/x"}, "not isolated: nothing changes"
    isolated(ports=[3306])
    argv, env = isolaterun.guarded(core.APPS_DIR / "toko", ["composer", "install"], {"PATH": "/bin", "SSH_AUTH_SOCK": "/x"})
    assert argv[:2] == ["/usr/bin/sandbox-exec", "-p"] and argv[3:] == ["composer", "install"] and "SSH_AUTH_SOCK" not in env
    closed = next(x for x in argv[2].splitlines() if x.startswith("(deny network-outbound"))
    assert '"localhost:3306"' not in closed and '"localhost:3307"' in closed and '"localhost:9100"' in closed


# ---------------------------------------------------------------- what was refused


def line(text, mark="MPSITUS:toko"):
    return f"Sandbox: {text}\n{mark}"


def test_a_refusal_is_read_with_its_program_and_place():
    site, r = isolatelog.parse(line("php-fpm(812) deny(1) file-read-data /Users/someuser/Documents/a b.txt"))
    assert site == "toko" and (r["program"], r["op"], r["what"], r["times"], r["never"], r["trial"]) == ("php-fpm", "file-read-data", "/Users/someuser/Documents/a b.txt", 1, False, False)
    assert r["offer"] == ["read", "/Users/someuser/Documents"]
    assert isolatelog.parse(line("node(1) deny(1) network-outbound remote:*:6379"))[1]["offer"] == ["port", "6379"]
    assert isolatelog.parse(line("php(1) deny(1) file-write-create /Users/someuser/x/a"))[1]["offer"] == ["write", "/Users/someuser/x"]
    assert isolatelog.parse(line("php(1) allow file-read-data /Users/someuser/x"))[1]["trial"]
    assert isolatelog.parse("19 duplicate reports for " + line("cat(1) deny(1) file-read-data /x"))[1]["times"] == 19


def test_what_nobody_can_allow_has_no_offer():
    r = isolatelog.parse(line("php(1) deny(1) file-read-data /Users/someuser/.ssh/id", "MPKERAS:toko"))[1]
    assert r["never"] and r["offer"] is None


@pytest.mark.parametrize(
    "message",
    [
        "",
        "x",
        "MPSITUS:toko",
        "Sandbox: a(1) deny(1) file-read-data /x",
        line("a(1) deny(1) file-read-data /x", "MPBUKTI:toko"),
        line("a(1) deny(1) file-read-data /x", "MPSITUS:../x"),
        line("bukan bentuknya"),
    ],
)
def test_other_lines_are_left_out(message):
    assert isolatelog.parse(message) is None


def test_a_site_cannot_write_in_the_list_of_another_one():
    """A name of a file can hold line breaks and a mark. Only the last line counts, and what cannot be printed is not shown."""
    site, r = isolatelog.parse(line("php(1) deny(1) file-read-data /x\nMPSITUS:lain\x1b[31m"))
    assert site == "toko" and "\n" not in r["what"] and "\x1b" not in r["what"] and r["offer"] is None


def test_the_folders_above_a_file_are_no_refusal_of_their_own(tmp_path):
    assert isolatelog.parse(line(f"php(1) deny(1) file-read-metadata {tmp_path}")) is None
    assert isolatelog.parse(line(f"php(1) deny(1) file-read-metadata {tmp_path}/tidak-ada"))[1]["offer"] == ["read", str(tmp_path)]


def test_the_same_refusal_is_one_row_and_the_newest_stay(top):
    row = lambda what, times=1: isolatelog.parse(line(f"php(1) deny(1) file-read-data {what}"))[1] | {"times": times}
    got = isolatelog.merged(isolatelog.merged([], [(10, row("/a")), (20, row("/a", 4))]), [(30, row("/a")), (5, row("/b"))])
    assert [(r["what"], r["times"], r["first"], r["last"]) for r in got] == [("/a", 6, 10, 30), ("/b", 1, 5, 5)]
    many = isolatelog.merged([], [(i, row(f"/f{i}")) for i in range(isolatelog.MAX_ROWS + 50)])
    assert len(many) == isolatelog.MAX_ROWS and many[0]["what"] == f"/f{isolatelog.MAX_ROWS + 49}"


def test_collecting_adds_up_and_reads_nothing_twice(top, monkeypatch):
    isolated()
    isolatebox.folders("toko")
    log = [(100, line("php(1) deny(1) file-read-data /a")), (100, line("php(1) deny(1) file-read-data /a", "MPSITUS:lain")), (105, line("php(1) deny(1) file-read-data /a"))]
    monkeypatch.setattr(isolatelog, "fetch", lambda seconds: log)
    assert isolatelog.collect(now=110) and isolatelog.collect(now=120)
    (r,) = isolatelog.read("toko")["rows"]
    assert (r["what"], r["times"]) == ("/a", 2) and isolatelog.file("toko").stat().st_mode & 0o777 == 0o600
    monkeypatch.setattr(isolatelog, "fetch", lambda seconds: None)
    assert not isolatelog.collect(now=130) and len(isolatelog.read("toko")["rows"]) == 1


def test_what_the_owner_allowed_leaves_the_list(top):
    isolatebox.folders("toko")
    new = [(1, isolatelog.parse(line(f"php(1) deny(1) {x}"))[1]) for x in ("file-read-data /d/a/x", "file-write-create /d/a/y", "network-outbound remote:*:6379", "file-read-data /d/ab/x")]
    isolatelog.write("toko", {"at": 1, "rows": isolatelog.merged([], new)})
    left = lambda *allow: {r["what"] for r in isolatelog.rows("toko", [{"kind": k, "what": w} for k, w in allow])}
    assert left(("read", "/d/a")) == {"/d/a/y", "remote:*:6379", "/d/ab/x"} and left(("write", "/d/a"), ("port", "6379")) == {"/d/ab/x"}


# ---------------------------------------------------------------- doors

LIB = Path(isolatebox.__file__).parent
# Modules that start PHP, Composer, artisan, npm or a program of the project in its folder, each with why that is right. A new one belongs in isolaterun.guarded().
STARTS = {
    "deploy.py": "guarded in run_all; git_pull runs no code of the project",
    "laravelqueue.py": "guarded",
    "laravelsetup.py": "guarded",
    "install.py": "makes a new project, which is no site yet",
}


def test_every_module_that_runs_artisan_goes_through_the_box():
    found = {p.name for p in LIB.glob("*.py") if '"artisan"' in p.read_text() and ("php_binary(" in p.read_text() or "phpx" in p.read_text())}
    assert found - {"previewrun.py"} == {*STARTS}, "previewrun.py has a box of its own"
    for name in ("deploy.py", "laravelqueue.py", "laravelsetup.py"):
        text = (LIB / name).read_text()
        starts = sum(text.count(x) for x in ("subprocess.run(\n", "subprocess.run(argv", "subprocess.run([", "(run or stream)("))
        assert text.count("isolaterun.guarded(") == starts, name


def test_the_panel_can_show_every_refusal():
    json.dumps(
        [
            isolatelog.parse(line(f"a(1) deny(1) {op} x"))[1] | {"words": isolatelog.words(op)}
            for op in ("file-read-data", "file-write-create", "network-outbound", "network-bind", "process-exec", "mach-lookup")
        ]
    )


def test_one_sentence_is_one_row(monkeypatch, tmp_path):
    """PHP asks for the size of a file and then for its data. To the reader that is the same thing twice."""
    row = lambda op, times, first, last, **kw: (
        {"program": "php-fpm", "op": op, "what": "/a/x", "times": times, "trial": False, "never": False, "offer": ["read", "/a"], "first": first, "last": last} | kw
    )
    kept = [row("file-read-data", 3, 20, 40), row("file-read-metadata", 5, 10, 39), row("file-write-create", 1, 20, 30, offer=["write", "/a"]), row("file-read-data", 1, 1, 2, program="node")]
    monkeypatch.setattr(isolatelog, "read", lambda name: {"at": 0, "rows": kept})
    got = isolatelog.rows("toko")
    assert [(r["program"], r["op"], r["times"], r["first"], r["last"]) for r in got] == [
        ("php-fpm", "file-read-data", 5, 10, 40),
        ("php-fpm", "file-write-create", 1, 20, 30),
        ("node", "file-read-data", 1, 1, 2),
    ]
    assert kept[0]["times"] == 3, "what is kept on disk stays as macOS told it"


@pytest.mark.parametrize(
    ("log", "why"),
    [
        ("Error: EPERM: operation not permitted, open '/x'\n    at Object.open\n{\n  errno: -1,\n  code: 'EPERM'\n}\n\nNode.js v26.15.1\n", "Error: EPERM: operation not permitted, open '/x'"),
        ('Traceback (most recent call last):\n  File "app.py", line 1\nPermissionError: [Errno 1] x\n', "PermissionError: [Errno 1] x"),
        ("panic: open /x: operation not permitted\n\ngoroutine 1 [running]:\nexit status 2\n", "panic: open /x: operation not permitted"),
        ("siap\nport sudah dipakai\n", "port sudah dipakai"),
        ("2026-12-31 16:05:17 tidak dijalankan: catatan rusak\nTypeError: y\n", "catatan rusak"),
        ("", ""),
    ],
)
def test_why_a_program_ended_is_what_it_said_about_it(tmp_path, log, why):
    f = tmp_path / "x.log"
    f.write_text(log)
    assert isolate.reason(f) == why


def test_the_last_words_of_the_old_app_are_not_why_the_new_one_fails(tmp_path, monkeypatch):
    """The app in the box is refused until it is stopped, and can say so after the log was emptied. That ended the way back halfway: the app was still starting, the
    record stayed unfinished, and the owner read that the site runs as before."""
    log, alive, up = tmp_path / "toko.log", [True], []
    log.write_text("lama\n")
    monkeypatch.setattr(isolate, "tasks", lambda d: [("worker", "toko", {"StandardOutPath": str(log)})])
    monkeypatch.setattr(isolate, "app_log", lambda name, app: log)

    def says():
        if alive[0]:
            with log.open("a") as f:
                f.write("tidak dijalankan: isolasi situs ini tidak tercatat menyala\n")

    def lc(what, target):
        says()
        if what == "bootout":
            alive[0] = False
        return subprocess.CompletedProcess([], 0 if alive[0] else 113, "", "")

    def load_again(kind, n):
        says()
        alive[0] = False
        return ""

    monkeypatch.setattr(isolate.worker, "lc", lc)
    monkeypatch.setattr(isolate.worker, "load_again", load_again)
    monkeypatch.setattr(isolate, "port_answers", lambda port: up.append(1) or len(up) > 2)
    isolate.start_tasks("toko", tmp_path, {"worker": "toko", "port": 3100}, boxed=False)
    assert len(up) == 3 and log.read_text() == ""
