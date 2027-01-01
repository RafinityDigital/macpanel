# ruff: noqa: F811 - the fixture of formkit.py
"""The contents of forms from end to end: the nginx blocks of public.py, `panel inspect` itself, and the box of formbox.py around it. The other tests have a stand-in for
one of the three.

What looks like an attack here are the samples of `macpanel waf test`, which do nothing anywhere."""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote_plus

import pytest
from formkit import IP, MODES, forms, real, until  # noqa: F401
from labcli import formbox, formset, public, waf, wafbody

GO = shutil.which("go")
ROOT = Path(__file__).parents[2]
pytestmark = [pytest.mark.macos, real, pytest.mark.skipif(sys.platform != "darwin" or not GO, reason="needs macOS and Go")]
BAD = b"isi=" + waf.SAMPLES["sqli"][0].encode()
WORD = "kata-sandi-karangan"  # never in the log


@pytest.fixture(scope="module")
def panel(tmp_path_factory):
    p = Path(os.path.realpath(tmp_path_factory.mktemp("panel"))) / "panel"
    r = subprocess.run([GO, "build", "-tags=no_fs_access,coraza.disabled_operators.validateSchema", "-o", str(p), "./cmd/panel"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return p


@pytest.fixture
def b(forms, panel, monkeypatch):
    top = Path(os.path.realpath(forms.tmp))
    for k, v in {"DIR": top / "inspect", "LOG": top / "forms.log"}.items():
        monkeypatch.setattr(formbox, k, v)
    formbox._knows.cache_clear()
    assert formbox._knows(str(panel), 1), "macpanel does not see that this panel has the program"
    forms.program = None

    def settings():
        text = json.dumps({"v": 1, "limit": formset.LIMIT, "sites": public.form_sites()}).encode()
        formbox.config().write_bytes(text)
        return hashlib.sha256(text).hexdigest()

    def follow():
        """What formbox.follow() does without launchd."""
        formbox.places()
        sha = settings()
        if forms.program and forms.program.poll() is None:
            forms.program.send_signal(signal.SIGHUP)
        else:
            run = ["--config", str(formbox.config()), "--log", str(formbox.LOG), "--run", str(formset.RUN)]
            forms.program = subprocess.Popen([formbox.SANDBOX, "-p", formbox.profile(panel), str(panel), "inspect", *run], cwd="/", env={"HOME": "/var/empty"})
        return formbox.until(10, sha)

    def found(n):
        """What it noted, as soon as that are n: it looks at a copy after it answered."""
        rows = lambda: formbox.LOG.read_text().splitlines()
        until(lambda: len(rows()) >= n, 20)
        time.sleep(0.2)  # and none too many
        return [wafbody.finding(x) for x in rows()]

    forms.follow, forms.found = follow, found
    yield forms
    if forms.program:
        forms.program.kill()
        forms.program.wait(10)
    formbox._knows.cache_clear()


def begin(b, **kw):
    b.add_all("app", **kw)
    b.start(inspector=False)
    assert b.follow() == ""


def test_what_a_site_refuses_and_what_it_only_notes(b):
    begin(b)
    good = f"nama=Budi&sandi={WORD}&isi=Halo%2C+saya+mau+pesan+dua.".encode()
    assert {b.ask(f"app-{m}", "/kontak", "POST", good, Content_Type="application/x-www-form-urlencoded").json["n"] for m in MODES} == {len(good)}
    bad = BAD + f"&sandi={WORD}".encode()
    got = {m: b.ask(f"app-{m}", "/kontak", "POST", bad, Content_Type="application/x-www-form-urlencoded", Accept="text/html") for m in MODES}
    assert [got[m].status for m in MODES] == [200, 200, 403] and got["log"].json["n"] == len(bad)
    rows = b.found(2)
    assert len(rows) == 2 and None not in rows and {(x["h"], x["v"], x["ip"], x["u"]) for x in rows} == {("app-log", "would", IP, "/kontak"), ("app-block", "block", IP, "/kontak")}
    assert all(h["f"] == ["isi"] and h["k"] == "sqli" for x in rows for h in x["r"]), rows
    [no] = [x["i"] for x in rows if x["v"] == "block"]
    assert no[:8] in got["block"].body.decode() and b.lines("app-block")[-1]["i"] == no[:8], "one number: on the page, in the log, and in what was found"
    text = formbox.LOG.read_text()
    assert WORD not in text and unquote_plus(waf.SAMPLES["sqli"][0]) not in text and "Halo" not in text


def test_a_page_without_forms_is_looked_after_too(b):
    """It answers 405 to whatever is sent, and that is no reason not to note it."""
    b.add_all("statis")
    b.start(app=False, inspector=False)
    assert b.follow() == ""
    assert [b.ask(f"statis-{m}", "/", "POST", BAD, Content_Type="application/x-www-form-urlencoded").status for m in MODES] == [405, 405, 403]
    assert sorted((x["h"], x["v"]) for x in b.found(2)) == [("statis-block", "block"), ("statis-log", "would")]


def test_what_the_owner_allows_passes_without_a_restart(b):
    begin(b)
    ask = lambda page: b.ask("app-block", page, "POST", BAD, Content_Type="application/x-www-form-urlencoded").status
    assert ask("/tulisan/simpan") == 403
    [x] = b.found(1)
    s = waf.load()
    s["body"]["sites"]["app-block"]["allow"] = [formset.allowed({"rule": h["id"], "page": x["u"], "field": h["f"][0]}) for h in x["r"]]
    waf.keep(s)
    pid = b.program.pid
    assert b.follow() == "" and b.program.pid == pid
    assert ask("/tulisan/simpan") == 200 and ask("/tulisan/lain") == 403


def test_every_rule_that_can_be_allowed_is_one_that_the_program_takes(b):
    """One entry that it does not take, and it refuses all the settings: then no new site is looked at."""
    begin(b)
    for rule in (200000, 200099, 911000, 948999):
        s = waf.load()
        s["body"]["sites"]["app-block"]["allow"] = [formset.allowed({"rule": rule, "page": "/a b/*".replace(" ", "%20"), "field": "isi[0].x-y"})]
        waf.keep(s)
        assert b.follow() == "", rule
    for rule in (199999, 200100, 910999, 949000, 999999):
        with pytest.raises(ValueError, match="aturan"):
            formset.allowed({"rule": rule, "page": "/a", "field": ""})


def test_uploads_and_pieces_arrive_whole(b):
    """The program answers before it has read them."""
    begin(b, own="client_max_body_size 30m;")
    big = os.urandom(20 << 20)
    want = hashlib.sha256(big).hexdigest()
    for m in MODES:
        assert b.ask(f"app-{m}", "/unggah", "POST", big, Content_Type="application/octet-stream").json["h"] == want, m
        r = b.ask(f"app-{m}", "/unggah", "POST", iter([big[i : i + 65536] for i in range(0, 4 << 20, 65536)]), chunked=True, Content_Type="application/octet-stream")
        assert r.json["h"] == hashlib.sha256(big[: 4 << 20]).hexdigest(), m
    assert {(x["h"], x["v"], x["why"]) for x in b.found(4)} == {("app-log", "skip", "big"), ("app-block", "skip", "big")}


def test_a_site_stays_open_when_the_program_dies_or_hangs(b):
    begin(b)
    ask = lambda: b.ask("app-block", "/kontak", "POST", BAD, Content_Type="application/x-www-form-urlencoded")
    assert ask().status == 403
    b.program.send_signal(signal.SIGSTOP)
    r = ask()
    assert r.status == 200 and 1500 < r.ms < 8000
    b.program.send_signal(signal.SIGCONT)
    b.program.kill()
    b.program.wait(10)
    r = ask()
    assert r.status == 200 and r.ms < 1500
    assert b.follow() == "" and ask().status == 403, "the sockets that it left behind are not in the way"
    b.program.terminate()
    assert b.program.wait(10) == 0 and not list(formset.RUN.glob("*.sock"))
