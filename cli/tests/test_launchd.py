"""LaunchAgent reload helper (labcli.launchd): wait until bootout is done, repeat a bootstrap that fails temporarily.
Regression 2026-12-16: bootstrap right after bootout failed with 'Bootstrap failed: 5: Input/output error'. No real launchctl."""

import subprocess

import pytest
from labcli import launchd as L

EIO = "Bootstrap failed: 5: Input/output error"


class Fake:
    """Fake launchctl: `print` succeeds `linger` more times after bootout; bootstrap fails `fail` times first."""

    def __init__(self, linger=0, fail=0, err=EIO):
        self.linger, self.fail, self.err = linger, fail, err
        self.calls = []

    def __call__(self, *a):
        self.calls.append(a)
        if a[0] == "print":
            if self.linger > 0:
                self.linger -= 1
                return subprocess.CompletedProcess(list(a), 0, "state = running", "")
            return subprocess.CompletedProcess(list(a), 113, "", "Could not find service")
        if a[0] == "bootstrap" and self.fail > 0:
            self.fail -= 1
            return subprocess.CompletedProcess(list(a), 5, "", self.err)
        return subprocess.CompletedProcess(list(a), 0, "", "")

    def ops(self):
        return [c[0] for c in self.calls]


def test_reload_waits_until_print_fails_before_bootstrap(monkeypatch):
    waits = []
    monkeypatch.setattr(L, "_sleep", waits.append)
    lc = Fake(linger=2)
    r = L.reload_job(lc, "gui/501", "com.x.y", "/tmp/com.x.y.plist")
    assert r.returncode == 0
    assert lc.ops() == ["bootout", "print", "print", "print", "bootstrap"]
    assert lc.calls[0] == ("bootout", "gui/501/com.x.y") and lc.calls[1] == ("print", "gui/501/com.x.y")
    assert lc.calls[-1] == ("bootstrap", "gui/501", "/tmp/com.x.y.plist")
    assert waits == [L.GONE_INTERVAL] * 2


def test_wait_gone_is_bounded_when_the_job_never_goes():
    lc = Fake(linger=10**6)
    assert L.wait_gone(lc, "gui/501/com.x.y") is False
    assert lc.ops().count("print") == L.GONE_TRIES


def test_bootstrap_retries_a_transient_failure(monkeypatch):
    waits = []
    monkeypatch.setattr(L, "_sleep", waits.append)
    lc = Fake(fail=2)
    r = L.bootstrap(lc, "gui/501", "/tmp/a.plist")
    assert r.returncode == 0 and lc.ops() == ["bootstrap"] * 3
    assert waits == [L.RETRY_DELAY] * 2


def test_bootstrap_gives_up_with_the_last_stderr():
    lc = Fake(fail=99, err="Bootstrap failed: 5: Input/output error (terakhir)")
    r = L.bootstrap(lc, "gui/501", "/tmp/a.plist")
    assert r.returncode == 5 and "terakhir" in r.stderr
    assert lc.ops() == ["bootstrap"] * L.BOOTSTRAP_TRIES


def test_injected_sleep_wins_over_module_default():
    waits = []
    L.bootstrap(Fake(fail=1), "gui/501", "/tmp/a.plist", sleep=waits.append)
    assert waits == [L.RETRY_DELAY]


@pytest.mark.parametrize("plist", ["/tmp/a.plist", __import__("pathlib").Path("/tmp/a.plist")])
def test_plist_path_is_passed_as_string(plist):
    lc = Fake()
    L.bootstrap(lc, "gui/501", plist)
    assert lc.calls == [("bootstrap", "gui/501", "/tmp/a.plist")]


def test_launchd_helper_imports_no_other_labcli_module():
    import sys

    src = subprocess.run(
        [sys.executable, "-c", "import labcli.launchd, sys; print(sorted(m for m in sys.modules if m.startswith('labcli.') and m != 'labcli.launchd'))"],
        capture_output=True,
        text=True,
        cwd=str(__import__("pathlib").Path(L.__file__).parents[1]),
    ).stdout
    assert src.strip() == "[]", src
