"""Updates: a failed read (brew, mise) must not show as "everything is up to date", and an npm app that was turned off on purpose
stays off after its upgrade."""

import json
from types import SimpleNamespace

import pytest
import test_update_apply as tua
from labcli import autoupdate, update

env = tua.env
args = tua.args

OUTDATED = {"formulae": [{"name": "wget", "installed_versions": ["1.24"], "current_version": "1.25"}], "casks": []}


class Mesin:
    """Fake `sh`: every command is told apart by its keyword; `gagal` = commands that exit with 1 and no output."""

    def __init__(self):
        self.gagal, self.calls, self.outdated = set(), [], OUTDATED

    def sh(self, cmd, **kw):
        c = [str(x) for x in cmd]
        self.calls.append(c)
        kind = " ".join(x for x in c[1:3] if not x.startswith("--json"))
        prog = c[0].rsplit("/", 1)[-1]
        key = f"{prog} {kind}".strip()
        if key in self.gagal:
            return SimpleNamespace(stdout="", stderr=f"Error: {key} tidak bisa dijalankan", returncode=1)
        out = {
            "brew outdated": json.dumps(self.outdated),
            "brew info": json.dumps({"formulae": [{"name": "wget", "tap": "homebrew/core", "installed": [{"version": "1.24"}]}], "casks": []}),
            "brew leaves": "wget\n",
            "brew services list": "Name Status User File\n",
            "mise outdated": "{}",
            "mise outdated --bump": "{}",
            "mise ls": "{}",
        }.get(key, "")
        return SimpleNamespace(stdout=out, stderr="", returncode=0)


@pytest.fixture
def mesin(monkeypatch, tmp_path):
    m = Mesin()
    update._GRAPH.clear()
    monkeypatch.setattr(update, "sh", m.sh)
    monkeypatch.setattr(autoupdate, "sh", m.sh)
    monkeypatch.setattr(update, "OPS", tmp_path / "server")
    monkeypatch.setattr(update, "ROOT", tmp_path)
    monkeypatch.setattr(update.dockerupdate, "items", lambda: ([], []))  # reads the real Docker apps of this Mac and asks GitHub
    monkeypatch.setattr(update, "brew_versions", lambda: {"wget": "1.24"})
    monkeypatch.setattr(update, "stream", lambda *a, **k: pytest.fail("must not run brew upgrade"))
    monkeypatch.setattr(update, "_backup_or_die", lambda *a, **k: pytest.fail("must not make a backup"))
    monkeypatch.setattr(autoupdate, "SU_PLIST", tmp_path / "tidak-ada.plist")
    yield m
    update._GRAPH.clear()


def test_healthy_read_has_no_errors(mesin):
    items, _pins, errors = update.collect()
    assert [i["name"] for i in items] == ["wget"] and errors == []


def test_nothing_outdated_is_not_an_error(mesin):
    mesin.outdated = {"formulae": [], "casks": []}
    items, _pins, errors = update.collect()
    assert items == [] and errors == []


def test_failed_brew_outdated_is_reported_not_shown_as_up_to_date(mesin, capsys):
    mesin.gagal.add("brew outdated")
    items, _pins, errors = update.collect()
    assert items == [] and "homebrew" in errors, "a failed read does not mean there are no updates"
    update.check(SimpleNamespace(json=False))
    out = capsys.readouterr().out
    assert "Homebrew: semua terbaru" not in out and "Gagal diperiksa: homebrew" in out


def test_automatic_update_records_the_failed_read_once(mesin):
    mesin.gagal |= {"brew outdated", "brew info"}
    _items, errors = autoupdate.survey()
    assert errors.count("homebrew") == 1


@pytest.mark.parametrize("target", ["wget", "lib:all"])
def test_apply_never_claims_up_to_date_when_the_read_failed(mesin, capsys, target):
    mesin.gagal.add("brew outdated")
    with pytest.raises(SystemExit) as e:
        update.apply(args(target))
    o = capsys.readouterr()
    assert e.value.code == 1 and "sudah versi terbaru" not in o.out
    assert "brew outdated gagal" in o.err and "tidak ada yang diubah" in o.err


@pytest.mark.parametrize("cmd", ["mise outdated", "mise outdated --bump", "mise ls"])
def test_failed_mise_read_is_reported(mesin, capsys, cmd):
    mesin.gagal.add(cmd)
    items, _pins, errors = update.collect()
    assert errors == ["mise"] and [i["name"] for i in items] == ["wget"], "the other sources must still be checked"
    update.check(SimpleNamespace(json=False))
    assert "mise: semua terbaru" not in capsys.readouterr().out


def test_mac_without_mise_is_not_a_crash_nor_a_permanent_warning(mesin, monkeypatch, tmp_path, capsys):
    real = mesin.sh

    def sh(cmd, **kw):
        if str(cmd[0]).endswith("/mise"):
            raise FileNotFoundError(2, "No such file or directory", str(cmd[0]))
        return real(cmd, **kw)

    monkeypatch.setattr(update, "sh", sh)
    items, _pins, errors = update.collect()
    assert [i["name"] for i in items] == ["wget"] and errors == []
    monkeypatch.setattr(update, "MISE", str(tmp_path / "mise"))
    with pytest.raises(SystemExit):
        update.apply(args("mise:node"))
    assert "mise belum terpasang" in capsys.readouterr().err


# ---------------------------------------------------------------- results of brew upgrade that cannot be confirmed


def test_target_that_did_not_change_is_reported_even_when_outdated_cannot_be_read(monkeypatch, env, fake):
    fake.versions.update(nss="3.1", zstd="1.5")
    fake.to.update(nss="3.2", zstd="1.6")
    fake.ignore = {"zstd"}
    monkeypatch.setattr(update, "outdated_names", lambda: None)  # `brew outdated` fails after the upgrade
    assert update.brew_upgrade(["nss", "zstd"], []) == update.EXIT_PARTIAL


fake = tua.fake


# ---------------------------------------------------------------- npm apps that were turned off on purpose


def launchctl(env):
    return [c[1] for c in env.calls if c and c[0] == "/bin/launchctl" and c[1] != "print"]


@pytest.fixture
def stopped(env, monkeypatch):
    """The user turned the service off (not loaded in launchd). kickstart fails; the port answers only while the job is loaded."""
    st = {"loaded": False, "sehat": True, "off": False}
    real = update.sh

    def sh(cmd, **kw):
        c = [str(x) for x in cmd]
        r = real(cmd, **kw)
        if c[0] != "/bin/launchctl":
            return r
        if c[1] == "kickstart" and not st["loaded"]:
            return SimpleNamespace(stdout="", stderr="Could not find service", returncode=113)
        if c[1] in ("enable", "disable"):
            st["off"] = c[1] == "disable"
        if c[1] == "bootstrap":
            if st["off"]:  # launchd refuses to load a label that is marked as off
                return SimpleNamespace(stdout="", stderr="Bootstrap failed: 5: Input/output error", returncode=5)
            st["loaded"] = True
        if c[1] == "bootout":
            st["loaded"] = False
        if c[1] == "print":
            return SimpleNamespace(stdout="", stderr="", returncode=0 if st["loaded"] else 113)
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(update, "sh", sh)
    monkeypatch.setattr(update.svcmod, "launchd_loaded", lambda label: st["loaded"])
    monkeypatch.setattr(update.svcmod, "launchd_disabled", lambda label: st["off"])
    monkeypatch.setattr(update, "_alive", lambda port, wait=45: st["loaded"] and st["sehat"])
    return st


def test_upgrade_of_a_stopped_npm_app_succeeds_and_leaves_it_stopped(env, stopped, capsys):
    update.apply(args("npm:9router"))
    assert len(tua.installs(env)) == 1, "the new version must be kept, not rolled back"
    assert stopped["loaded"] is False, "a service the user turned off must stay off"
    assert launchctl(env) == ["bootstrap", "bootout"], "started for a moment, only for the health check"
    assert "tetap dimatikan" in capsys.readouterr().out


@pytest.mark.parametrize("sehat", [True, False])
def test_upgrade_keeps_the_stop_mark_that_survives_a_restart(env, stopped, sehat):
    stopped.update(off=True, sehat=sehat)
    if sehat:
        update.apply(args("npm:9router"))
        assert launchctl(env) == ["enable", "bootstrap", "disable", "bootout"], "the off mark must be set again before the health check, not after"
    else:
        with pytest.raises(SystemExit):
            update.apply(args("npm:9router"))
    assert (stopped["loaded"], stopped["off"]) == (False, True), "a service stopped with Stop must stay off, also after the Mac restarts"


def test_unhealthy_upgrade_of_a_stopped_npm_app_is_rolled_back_and_left_stopped(env, stopped, capsys):
    stopped["sehat"] = False
    with pytest.raises(SystemExit):
        update.apply(args("npm:9router"))
    assert "9router@0.5.119" in tua.installs(env)[1], "the package must be rolled back"
    assert stopped["loaded"] is False, "a rollback must not start a service the user turned off"
