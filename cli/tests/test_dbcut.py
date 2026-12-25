import pytest
from labcli import dbcut, dbver
from labcli import dbswitch as sw

DBS = {"databases": {"app": {"public.t": 3}}, "users": ["u"]}


class Fake(dbcut.Driver):
    def __init__(self, fail=None, commit_fail=False):
        self.calls, self.fail, self.commit_fail = [], fail, commit_fail
        self._src = sw.Inst("pgsql", "17", "/s", 5432, "p")
        self.dst = sw.Inst("pgsql", "18", "/d", 1, "p")

    def _do(self, name):
        self.calls.append(name)
        if self.fail == name:
            raise sw.SwitchError(f"{name} meledak")

    def src(self):
        return self._src

    def prepare_dst(self):
        self._do("prepare")
        return self.dst

    def freeze(self):
        self._do("freeze")

    def unfreeze(self):
        self._do("unfreeze")

    def stop_src(self):
        self._do("stop_src")

    def activate_dst(self):
        self._do("activate")
        return self.dst

    def restart_src(self):
        self._do("restart_src")

    def discard_dst(self):
        self._do("discard")

    def commit(self):
        self.calls.append("commit")
        if self.commit_fail:
            raise sw.SwitchError("commit meledak")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    state = {"after": DBS}
    monkeypatch.setattr(sw, "migrate", lambda s, d, w: DBS)
    monkeypatch.setattr(sw, "fingerprint", lambda i: state["after"])
    return state


def run(d, tmp_path, target="18"):
    logs = []
    try:
        return dbcut.switch(d, target, tmp_path / "w", log=logs.append), logs, None
    except sw.SwitchError as e:
        return None, logs, e


def test_success_order_and_version_recorded_last(env, tmp_path):
    d = Fake()
    r, _, e = run(d, tmp_path)
    assert e is None and r["ok"] and r["from"] == "17" and r["to"] == "18" and r["databases"] == 1
    assert d.calls == ["prepare", "freeze", "stop_src", "activate", "commit"]
    assert dbver.active("pgsql") == "18"


def test_prepare_failure_does_not_freeze_or_discard(env, tmp_path):
    d = Fake(fail="prepare")
    run(d, tmp_path)
    assert d.calls == ["prepare"]


def test_freeze_failure_discards_destination_and_thaws(env, tmp_path):
    d = Fake(fail="freeze")
    run(d, tmp_path)
    # a freeze that fails can leave half an effect behind, so it is unfrozen anyway (idempotent) and the target is discarded
    assert d.calls == ["prepare", "freeze", "discard", "unfreeze"]
    assert "stop_src" not in d.calls and dbver.active("pgsql") == "17"


def test_verification_mismatch_aborts_before_touching_services(env, tmp_path, monkeypatch):
    bad = {"databases": {"app": {"public.t": 2}}, "users": ["u"]}
    calls = {"n": 0}

    def fp(i):
        calls["n"] += 1
        return bad

    monkeypatch.setattr(sw, "fingerprint", fp)
    d = Fake()
    r, _, e = run(d, tmp_path)
    assert r is None and "verifikasi gagal" in str(e) and "public.t" in str(e)
    assert d.calls == ["prepare", "freeze", "discard", "unfreeze"]
    assert "stop_src" not in d.calls and dbver.active("pgsql") == "17"


def test_failure_when_stopping_source_restarts_it_and_thaws(env, tmp_path):
    d = Fake(fail="stop_src")
    r, _, e = run(d, tmp_path)
    assert r is None
    assert d.calls == ["prepare", "freeze", "stop_src", "discard", "restart_src", "unfreeze"]
    assert dbver.active("pgsql") == "17"


def test_failure_when_activating_destination_rolls_back_fully(env, tmp_path):
    d = Fake(fail="activate")
    r, _, e = run(d, tmp_path)
    assert r is None and "sumber dipulihkan" in str(e)
    assert d.calls == ["prepare", "freeze", "stop_src", "activate", "discard", "restart_src", "unfreeze"]
    assert dbver.active("pgsql") == "17"


def test_mismatch_on_live_port_rolls_back_and_keeps_old_version(env, tmp_path, monkeypatch):
    seq = iter([DBS, {"databases": {}, "users": []}])
    monkeypatch.setattr(sw, "fingerprint", lambda i: next(seq))
    d = Fake()
    r, _, e = run(d, tmp_path)
    assert r is None and "port live" in str(e)
    assert d.calls[-3:] == ["discard", "restart_src", "unfreeze"]
    assert dbver.active("pgsql") == "17"


def test_commit_failure_rolls_back_and_does_not_record_version(env, tmp_path):
    d = Fake(commit_fail=True)
    r, _, e = run(d, tmp_path)
    assert r is None and dbver.active("pgsql") == "17"
    assert d.calls[-3:] == ["discard", "restart_src", "unfreeze"]


def test_rollback_continues_even_if_a_recovery_step_fails(env, tmp_path):
    class Both(Fake):
        def activate_dst(self):
            self.calls.append("activate")
            raise sw.SwitchError("aktivasi gagal")

    d = Both(fail="restart_src")  # activation fails, then starting the source fails too
    r, logs, e = run(d, tmp_path)
    assert r is None and "restart_src meledak" in str(e) and "aktivasi gagal" in str(e)
    assert d.calls[-3:] == ["discard", "restart_src", "unfreeze"]  # unfreeze is still tried
    assert any("PERHATIAN" in x for x in logs)
    assert dbver.active("pgsql") == "17"


def test_keyboard_interrupt_still_thaws_and_restores(env, tmp_path, monkeypatch):
    monkeypatch.setattr(sw, "migrate", lambda s, d, w: (_ for _ in ()).throw(KeyboardInterrupt()))
    d = Fake()
    with pytest.raises(sw.SwitchError):
        dbcut.switch(d, "18", tmp_path / "w", log=lambda m: None)
    assert d.calls == ["prepare", "freeze", "discard", "unfreeze"]
    assert dbver.active("pgsql") == "17"


def test_strip_pg_freeze_only_removes_the_freeze_line(tmp_path):
    f = tmp_path / "postgresql.auto.conf"
    f.write_text("# Do not edit\nmax_connections = '50'\ndefault_transaction_read_only = 'on'\n")
    assert dbcut.strip_pg_freeze(tmp_path) is True
    assert f.read_text() == "# Do not edit\nmax_connections = '50'\n"
    assert dbcut.strip_pg_freeze(tmp_path) is False
    assert dbcut.strip_pg_freeze(tmp_path / "tidak-ada") is False
