"""The program that looks at the contents of forms (formbox.py): started, reloaded, healed and stopped by a launchd of a few lines, in the real sandbox-exec.

The panel is a small Go program that is built for the test. It does what KONTRAK says of `panel inspect` for its sockets and settings, and tries what it is told to from
inside its box."""

import hashlib
import http.client
import json
import os
import plistlib
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import boxkit, core, formbox, formset, isolatebox, launchd

GO = shutil.which("go")
pytestmark = [pytest.mark.macos, pytest.mark.skipif(sys.platform != "darwin" or not GO, reason="needs macOS and Go")]
CLI = Path(__file__).parents[1]
SITES = {"toko": {"profile": "common", "allow": []}}

PANEL = """package main

import (
	"crypto/sha256"
	"encoding/json"
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"syscall"
	"time"
)

var conf, logf, run string
var sum, bad string

func load() {
	b, err := os.ReadFile(conf)
	var v map[string]any
	if err == nil {
		err = json.Unmarshal(b, &v)
	}
	p, _ := v["pass"].(map[string]any)
	_, old := p["ditolak"]
	if _, no := v["sites"].(map[string]any)["ditolak"]; err != nil || no || old {
		bad = "setelan"
		return
	}
	bad, sum = "", fmt.Sprintf("%x", sha256.Sum256(b))
}

func try(what, p string) error {
	switch what {
	case "read":
		f, err := os.Open(p)
		if err == nil {
			_, err = f.Stat()
			f.Close()
		}
		return err
	case "write":
		f, err := os.OpenFile(p, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
		if err == nil {
			f.Close()
		}
		return err
	case "remove":
		return os.Remove(p)
	case "run":
		return exec.Command(p).Run()
	case "listen":
		l, err := net.Listen("tcp", p)
		if err == nil {
			l.Close()
		}
		return err
	}
	c, err := net.DialTimeout(what, p, time.Second)
	if err == nil {
		c.Close()
	}
	return err
}

func main() {
	fs := flag.NewFlagSet("inspect", flag.ExitOnError)
	fs.StringVar(&conf, "config", "", "")
	fs.StringVar(&logf, "log", "", "")
	fs.StringVar(&run, "run", "", "")
	_ = fs.Parse(os.Args[2:])
	load()
	hup := make(chan os.Signal, 1)
	signal.Notify(hup, syscall.SIGHUP)
	go func() {
		for range hup {
			load()
		}
	}()
	started := time.Now().Unix()
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"v": 1, "started": started, "config": sum, "error": bad, "crs": "4.25.0", "pid": os.Getpid()})
	})
	http.HandleFunc("/try", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, try(r.FormValue("what"), r.FormValue("p")))
	})
	for _, n := range []string{"log", "ask", "status"} {
		p := run + "/" + n + ".sock"
		_ = os.Remove(p)
		l, err := net.Listen("unix", p)
		if err == nil {
			err = os.Chmod(p, 0o600)
		}
		if err != nil {
			fmt.Println(err)
			os.Exit(1)
		}
		go http.Serve(l, nil)
	}
	select {}
}
"""
OLD = """package main

import (
	"flag"
	"os"
)

func main() {
	fs := flag.NewFlagSet("panel", flag.ExitOnError)
	fs.String("db", "", "path of the database")
	_ = fs.Parse(os.Args[2:])
	os.Exit(2)
}
"""
SERVE = """import json, sys
from pathlib import Path
sys.path.insert(0, {cli!r})
from labcli import core, formbox, formset, isolatebox, launchd
v = json.loads({v!r})
core.HOME = Path(v["home"])
formset.RUN = Path(v["run"])
launchd.panel_bin = lambda: Path(v["panel"])
isolatebox.bait_folder = lambda: Path(v["bait"])
for k in ("DIR", "LOG", "OUTPUT", "AGENTS"): setattr(formbox, k, Path(v[k]))
sys.exit(formbox.serve())
"""


@pytest.fixture(scope="module")
def programs(tmp_path_factory):
    d = tmp_path_factory.mktemp("panel")
    for name, code in (("baru", PANEL), ("lama", OLD)):
        (d / name).mkdir()
        (d / name / "main.go").write_text(code)
        (d / name / "go.mod").write_text("module contoh\n\ngo 1.24\n")
        r = subprocess.run([GO, "build", "-o", d / f"panel-{name}", "."], cwd=d / name, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    return d


@pytest.fixture
def mac(tmp_path, monkeypatch, programs):
    top = Path(os.path.realpath(tempfile.mkdtemp(prefix="mpi")))  # a socket path has room for 104 bytes
    m = SimpleNamespace(top=top, panel=top / "panel", run=top / "run", calls=[], proc=None, loaded=False, programs=programs, home=top / "home")
    shutil.copy2(programs / "panel-baru", m.panel)
    past = time.time() - 60
    os.utime(m.panel, (past, past))
    v = {"DIR": top / "server/inspect", "LOG": top / "log/forms.log", "OUTPUT": top / "home/Library/Logs/inspect.log", "AGENTS": top / "home/Library/LaunchAgents"}
    for k, p in v.items():
        monkeypatch.setattr(formbox, k, p)
    bait = top / "home/Library/Caches/macpanel-bait"
    monkeypatch.setattr(formset, "RUN", m.run)
    monkeypatch.setattr(launchd, "panel_bin", lambda: m.panel)
    monkeypatch.setattr(isolatebox, "bait_folder", lambda: bait)
    monkeypatch.setattr(formbox, "older", lambda d: False)  # the program was put there a moment ago
    m.values = {**{k: str(p) for k, p in v.items()}, "home": str(m.home), "run": str(m.run), "panel": str(m.panel), "bait": str(bait)}
    m.patch = ""

    def lc(*a):
        """launchctl for this one job."""
        m.calls.append(a)
        ok = lambda yes, text="": subprocess.CompletedProcess(a, 0 if yes else 3, text, "")
        if a[0] == "bootstrap":
            job = plistlib.loads(Path(a[2]).read_bytes())
            assert job["ProgramArguments"] == ["/bin/bash", "-c", formbox.START, core.LABBIN] and job["Label"] == formbox.LABEL
            code = SERVE.format(cli=str(CLI), v=json.dumps(m.values)).replace("sys.exit(", m.patch + "\nsys.exit(")
            with open(job["StandardOutPath"], "ab") as out:
                m.proc = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.DEVNULL, stdout=out, stderr=out, env={"PATH": "/usr/bin:/bin", "HOME": str(m.home)})
            m.loaded = True
            return ok(True)
        if a[0] == "bootout":
            was, m.loaded = m.loaded, False
            end()
            return ok(was)
        if a[0] == "print":
            return ok(m.loaded)
        if a[0] == "kill":
            m.proc.send_signal(getattr(signal, a[1]))
            return ok(True)
        raise AssertionError(a)

    def end():
        if m.proc and m.proc.poll() is None:
            m.proc.send_signal(signal.SIGCONT)
            m.proc.terminate()
            m.proc.wait(10)

    monkeypatch.setattr(formbox, "lc", lc)
    formbox._knows.cache_clear()
    yield m
    end()
    formbox._knows.cache_clear()
    shutil.rmtree(top, ignore_errors=True)


def did(m):
    out, m.calls = [a[0] for a in m.calls if a[0] != "print"], []
    return out


def attempt(m, what, p):
    """What the running program gets when it tries this."""
    c = http.client.HTTPConnection("localhost")
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(5)
        s.connect(str(m.run / "status.sock"))
        c.sock = s
        c.request("GET", f"/try?what={what}&p={p}")
        return c.getresponse().read().decode()


def test_it_runs_only_while_a_site_uses_it(mac):
    assert formbox.follow({}) == "" and did(mac) == [], "nothing is asked of launchd on a Mac without open sites"
    assert formbox.follow(SITES) == "" and did(mac) == ["bootout", "bootstrap"]
    text = formbox.config().read_bytes()
    assert json.loads(text) == {"v": 1, "limit": 131072, "sites": SITES} and formbox.config().stat().st_mode & 0o777 == 0o600
    d, why = formbox.look()
    assert why == "" and d["config"] == hashlib.sha256(text).hexdigest() and mac.run.stat().st_mode & 0o777 == 0o700
    assert formbox.follow(SITES) == "" and did(mac) == [], "the same settings change nothing"
    more = SITES | {"blog": {"profile": "wordpress", "allow": [{"rule": 941100, "page": "/simpan", "field": "isi"}]}}
    assert formbox.follow(more) == "" and did(mac) == ["kill"] and formbox.look()[0]["pid"] == d["pid"], "new settings do not stop it"
    assert formbox.look()[0]["config"] == hashlib.sha256(formbox.config().read_bytes()).hexdigest()
    assert formbox.follow({}) == "" and did(mac) == ["bootout"]
    assert mac.proc.poll() is not None and not formbox.plist().exists() and not formbox.config().exists()
    assert formbox.follow({}) == "" and did(mac) == []


@pytest.mark.parametrize(("how", "why"), [(signal.SIGKILL, "stopped"), (signal.SIGSTOP, "stuck")])
def test_it_is_started_again_only_when_that_is_asked_for(mac, monkeypatch, how, why):
    monkeypatch.setattr(formbox, "ANSWER_S", 0.5)
    assert formbox.follow(SITES) == ""
    old = formbox.look()[0]["pid"]
    mac.proc.send_signal(how)
    time.sleep(0.2)
    did(mac)
    assert formbox.look() == ({}, why)
    assert formbox.follow(SITES) == formbox.WHY[why] and did(mac) == [], "a change to a site does not wait for it"
    assert formbox.follow(SITES, again=True) == "" and did(mac) == ["bootout", "bootstrap"] and formbox.look()[0]["pid"] != old


def test_it_also_runs_for_a_site_under_attack_alone(mac):
    gate = {"toko": {"key": "a" * 64, "since": 1798800000}}
    assert formbox.follow({}, False, gate) == "" and did(mac) == ["bootout", "bootstrap"]
    assert json.loads(formbox.config().read_bytes()) == {"v": 1, "limit": 131072, "sites": {}, "pass": gate} and formbox.config().stat().st_mode & 0o777 == 0o600
    assert formbox.follow(SITES, False, gate) == "" and did(mac) == ["kill"]
    assert formbox.follow({}, False, {}) == "" and did(mac) == ["bootout"] and not formbox.config().exists(), "the keys go with it"


def test_a_program_that_refuses_the_keys_still_looks_at_the_forms(mac):
    """One of 1.16 refuses all its settings when there is something in them that it does not know."""
    assert formbox.follow(SITES, False, {"ditolak": {"key": "a" * 64, "since": 1}}) == formbox.WHY["config"]
    assert json.loads(formbox.config().read_bytes()) == {"v": 1, "limit": 131072, "sites": SITES} and formbox.look()[1] == ""


def test_settings_that_it_refuses_are_told(mac):
    assert formbox.follow(SITES) == ""
    assert formbox.follow({"ditolak": SITES["toko"]}) == formbox.WHY["config"] and mac.proc.poll() is None
    assert formbox.follow(SITES) == ""


def test_an_update_of_the_panel_starts_the_new_one(mac, monkeypatch):
    assert formbox.follow(SITES) == ""
    old = formbox.look()[0]["pid"]
    did(mac)
    assert not formbox.older({}) and formbox.follow(SITES) == "" and did(mac) == []
    monkeypatch.setattr(formbox, "older", lambda d: d.get("pid") == old)
    assert formbox.follow(SITES) == "" and did(mac) == ["bootout", "bootstrap"] and formbox.look()[0]["pid"] != old


def test_older_goes_by_the_file_of_the_panel(tmp_path, monkeypatch):
    f = tmp_path / "panel"
    f.write_text("")
    monkeypatch.setattr(launchd, "panel_bin", lambda: f)
    now = int(f.stat().st_ctime)
    assert formbox.older({"started": now - 5}) and not formbox.older({"started": now}) and not formbox.older({}) and not formbox.older({"started": "x"})


def test_a_panel_without_the_program_starts_nothing(mac):
    """After going back to an older version, or before the panel is built."""
    assert formbox.follow(SITES) == ""
    shutil.copy2(mac.programs / "panel-lama", mac.panel)
    formbox._knows.cache_clear()
    did(mac)
    assert not formbox.supported() and formbox.follow(SITES) == formbox.WHY["missing"]
    assert did(mac) == ["bootout"] and mac.proc.poll() is not None
    mac.panel.unlink()
    assert not formbox.supported() and formbox.follow(SITES) == formbox.WHY["missing"] and did(mac) == []


def test_the_box_is_closed(mac):
    """Tried by the running program itself. A refusal of macOS, not a file that happens to be missing."""
    private = mac.home / ".config/macminiops/db.env"
    private.parent.mkdir(parents=True)
    private.write_text("RAHASIA=1")
    (mac.top / "MacPanel/server/nginx/guard").mkdir(parents=True)
    (mac.top / "MacPanel/server/nginx/guard/guard.json").write_text("{}")
    assert formbox.follow(SITES) == ""
    with socket.socket() as here:
        here.bind(("127.0.0.1", 0))
        here.listen()
        for what, p in (
            ("read", private),
            ("read", mac.home),
            ("read", mac.top / "MacPanel/server/nginx/guard/guard.json"),
            ("write", formbox.config()),
            ("write", mac.top / "baru"),
            ("remove", formbox.LOG),
            ("remove", formbox.config()),
            ("tcp", f"127.0.0.1:{here.getsockname()[1]}"),
            ("tcp", "192.0.2.1:443"),
            ("listen", "127.0.0.1:0"),
            ("unix", "/private/var/run/mDNSResponder"),
            ("run", "/usr/bin/true"),
        ):
            assert "not permitted" in attempt(mac, what, p), (what, p)
    for what, p in (("read", formbox.config()), ("write", formbox.LOG), ("write", mac.run / "x")):
        assert attempt(mac, what, p) == "<nil>", (what, p)
    env = subprocess.run(["/bin/ps", "eww", "-o", "command=", "-p", str(mac.proc.pid)], capture_output=True, text=True).stdout
    assert str(mac.home) not in env.split("--run")[1], "nothing of the account in its environment"
    assert private.read_text() == "RAHASIA=1" and not (mac.top / "baru").exists()


def test_it_does_not_start_when_the_box_does_not_hold(mac, monkeypatch):
    formbox.places()
    formbox.config().write_text("{}")
    good = formbox.profile(mac.panel.resolve(), trial=True)
    formbox.prove(good)
    for weak in ("(version 1)\n(allow default)\n", good.replace("(deny default)", "(deny default)\n(allow network-outbound)"), good + "(allow file-read*)\n", "(version 1)\n(deny default)\n"):
        with pytest.raises(boxkit.Unproven):
            formbox.prove(weak)
    left = [p for d in (mac.run, formbox.DIR, isolatebox.bait_folder()) for p in d.iterdir()]
    assert left == [formbox.config()], "the proof leaves nothing behind"
    monkeypatch.setattr(formbox, "START_S", 3)
    mac.patch = "formbox.SANDBOX = '/usr/bin/true'"
    why = formbox.follow(SITES)
    assert "kurungannya" in why and mac.proc.wait(5) == 75 and formbox.look()[1] == "stopped", "and the owner reads the reason"


def test_what_launchd_gets(mac, tmp_path, monkeypatch):
    """A version of MacPanel that does not know the command ends at once, and launchd leaves it at that."""
    prog = tmp_path / "macpanel"
    monkeypatch.setattr(core, "LABBIN", str(prog))
    a = formbox.agent()
    assert a["RunAtLoad"] and a["KeepAlive"] == {"SuccessfulExit": False}
    run = lambda: subprocess.run(a["ProgramArguments"], capture_output=True, text=True)
    assert run().returncode == 0, "MacPanel is gone"
    for text, code, out in (("exit 2", 0, ""), ('[ "$3" = -h ] && exit 0; echo "$$ $*"; exit 75', 75, "waf body _serve")):
        prog.write_text(f"#!/bin/bash\n{text}\n")
        prog.chmod(0o755)
        r = run()
        assert r.returncode == code and out in r.stdout and not r.stderr
    p = subprocess.Popen(a["ProgramArguments"], stdout=subprocess.PIPE, text=True)
    assert p.communicate()[0].split()[0] == str(p.pid), "launchd signals the program itself"
    assert formbox.serve() == 0, "without settings there is nothing to do, and launchd does not try again"
