import signal
import subprocess
import sys
import time

import pytest
from labcli import core


def test_die_exits_with_message(capsys):
    with pytest.raises(SystemExit) as e:
        core.die("rusak")
    assert e.value.code == 1
    assert capsys.readouterr().err == "macpanel: rusak\n"


def test_die_custom_code():
    with pytest.raises(SystemExit) as e:
        core.die("x", 3)
    assert e.value.code == 3


def test_sh_captures_output_and_does_not_use_a_shell():
    r = core.sh(["echo", "a;b && c"])
    assert r.returncode == 0 and r.stdout == "a;b && c\n"  # shell metacharacters are not interpreted


def test_sh_check_dies_on_failure(capsys):
    with pytest.raises(SystemExit):
        core.sh([sys.executable, "-c", "import sys; print('boom', file=sys.stderr); sys.exit(2)"], check=True)
    assert "boom" in capsys.readouterr().err


def test_sh_without_check_returns_failure():
    assert core.sh([sys.executable, "-c", "import sys; sys.exit(4)"]).returncode == 4


def test_stream_returns_exit_code():
    assert core.stream([sys.executable, "-c", "import sys; sys.exit(5)"]) == 5


def test_a_child_that_ignores_the_stop_signal_is_ended_after_a_while(monkeypatch):
    monkeypatch.setattr(core, "CHILD_GRACE", 0.3)

    def stop(*_):
        raise KeyboardInterrupt

    old = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, 0.5)
    at = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            core.stream([sys.executable, "-c", "import time; time.sleep(30)"])
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
    assert time.monotonic() - at < 10


def test_env_has_no_surprises():
    assert core.ENV["PATH"].startswith("/opt/homebrew/bin")
    assert core.ENV["HOMEBREW_NO_AUTO_UPDATE"] == "1"


def test_core_does_not_import_domain_modules():
    # the foundation must not depend on a domain module (direction of dependency: domain -> core)
    src = subprocess.run(
        [sys.executable, "-c", "import labcli.core as c, sys; print(sorted(m for m in sys.modules if m.startswith('labcli.') and m != 'labcli.core'))"],
        capture_output=True,
        text=True,
        cwd=str(__import__("pathlib").Path(core.__file__).parents[1]),
    ).stdout
    assert src.strip() == "[]", src
