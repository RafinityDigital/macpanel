import pytest
from labcli import dbswitch as sw
from labcli import dbver

GB = 1 << 30


@pytest.fixture(autouse=True)
def dflt(tmp_path, monkeypatch):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "none.json"))


def ok_exists(_):
    return True


def test_preflight_passes_for_a_newer_installed_target():
    assert sw.preflight("pgsql", "18", free_bytes=50 * GB, data_bytes_=GB, exists=ok_exists) == []
    assert sw.preflight("mysql", "9.7", free_bytes=50 * GB, data_bytes_=GB, exists=ok_exists) == []
    assert sw.preflight("mariadb", "12.3", free_bytes=50 * GB, data_bytes_=GB, exists=ok_exists) == []


def test_preflight_refuses_same_and_downgrade():
    assert "sudah versi aktif" in sw.preflight("pgsql", "17", 50 * GB, GB, ok_exists)[0]
    assert "menurunkan" in sw.preflight("pgsql", "16", 50 * GB, GB, ok_exists)[0]
    assert "menurunkan" in sw.preflight("mariadb", "10.11", 50 * GB, GB, ok_exists)[0]
    assert "menurunkan" in sw.preflight("mysql", "8.0", 50 * GB, GB, ok_exists)[0]


def test_preflight_compares_versions_numerically_not_as_text():
    # As text "9.9" > "11.8" and "10.0" < "8.4", so both answers would be the other way round.
    assert any("menurunkan" in p for p in sw.preflight("mariadb", "9.9", 50 * GB, GB, ok_exists))
    assert not any("menurunkan" in p for p in sw.preflight("mysql", "10.0", 50 * GB, GB, ok_exists))
    assert sw.vkey("9.9") < sw.vkey("11.8") and sw.vkey("10.0") > sw.vkey("8.4")


def test_preflight_requires_target_formula_installed():
    p = sw.preflight("pgsql", "18", 50 * GB, GB, lambda _: False)
    assert any("belum terpasang" in x and "postgresql@18" in x for x in p)


def test_preflight_disk_and_size_limits():
    assert any("ruang disk kurang" in x for x in sw.preflight("pgsql", "18", free_bytes=GB, data_bytes_=2 * GB, exists=ok_exists))
    assert any("8 GB" in x for x in sw.preflight("pgsql", "18", free_bytes=500 * GB, data_bytes_=9 * GB, exists=ok_exists))
    assert sw.preflight("pgsql", "18", free_bytes=3 * GB + GB + 1, data_bytes_=GB, exists=ok_exists) == []


@pytest.mark.parametrize("bad", ["", "x", "18;id", "../18", "18.1.1", "1000", None])
def test_preflight_rejects_malformed_versions(bad):
    assert sw.preflight("pgsql", bad, 50 * GB, GB, ok_exists) == ["format versi tidak valid"]


def test_preflight_unknown_engine():
    assert sw.preflight("oracle", "18") == ["mesin tidak dikenal"]


def fp(**dbs):
    return {"databases": dbs, "users": ["a@h"]}


def test_diff_identical_is_empty():
    a = fp(app={"users": 250, "logs": 1000}, kosong={})
    assert sw.diff(a, {"databases": {"app": {"users": 250, "logs": 1000}, "kosong": {}}, "users": ["a@h"]}) == []


def test_diff_reports_row_count_missing_table_db_and_users():
    a = fp(app={"users": 250, "logs": 5}, x={"t": 1})
    b = {"databases": {"app": {"users": 247}}, "users": ["b@h"]}
    out = "\n".join(sw.diff(a, b))
    assert "app.users: sumber=250 tujuan=247" in out
    assert "app.logs: sumber=5 tujuan=None" in out
    assert "database x: hanya ada di sumber" in out
    assert "pengguna berbeda" in out


def test_diff_empty_vs_zero_rows_is_not_masked():
    assert sw.diff(fp(a={"t": 0}), {"databases": {"a": {}}, "users": ["a@h"]}) != []


def test_live_inst_reads_password_without_exposing_it(tmp_path):
    env = tmp_path / "db.env"
    env.write_text("# x\nPOSTGRES_PASSWORD='s3cret-xyz'\nMARIADB_ROOT_PASSWORD=maria\n")
    i = sw.live_inst("pgsql", env)
    assert i.rootpw == "s3cret-xyz" and i.port == 5432 and i.ver == "17"
    assert sw.live_inst("mariadb", env).port == 3306
    with pytest.raises(sw.SwitchError) as e:
        sw.live_inst("mysql", env)
    assert "s3cret-xyz" not in str(e.value) and "MySQL" in str(e.value)
    with pytest.raises(sw.SwitchError):
        sw.live_inst("pgsql", tmp_path / "tidak-ada")


def test_live_inst_follows_active_version(tmp_path, monkeypatch):
    p = tmp_path / "v.json"
    dbver.save("pgsql", "18", p)
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(p))
    env = tmp_path / "db.env"
    env.write_text("POSTGRES_PASSWORD=x\n")
    i = sw.live_inst("pgsql", env)
    assert i.ver == "18" and i.bin == "/opt/homebrew/opt/postgresql@18/bin/" and i.datadir.endswith("postgresql@18")


def test_migrate_refuses_unusual_database_names(monkeypatch):
    src = sw.Inst("mysql", "8.4", "/x", 1, "p")
    monkeypatch.setattr(sw, "my_cli", lambda i, sql, extra=(), check=True: type("R", (), {"stdout": "ok_db\nbad`name\n"})())
    with pytest.raises(sw.SwitchError, match="tidak biasa"):
        sw.user_dbs(src)


def test_migrate_refuses_engine_mismatch(tmp_path):
    with pytest.raises(sw.SwitchError, match="harus sama"):
        sw.migrate(sw.Inst("pgsql", "17", "/x", 1, "p"), sw.Inst("mysql", "9.7", "/y", 2, "p"), tmp_path / "w")


def test_new_temp_is_private_and_uses_a_random_port_and_password(tmp_path):
    a, b = sw.new_temp("pgsql", "18"), sw.new_temp("pgsql", "18")
    try:
        assert oct(__import__("os").stat(a.run).st_mode & 0o777) == "0o700"
        assert a.port != b.port or a.rootpw != b.rootpw and a.rootpw != b.rootpw
        assert a.rootpw != b.rootpw and len(a.rootpw) >= 20
    finally:
        sw.destroy_temp(a)
        sw.destroy_temp(b)
    assert not __import__("pathlib").Path(a.run).exists()


def test_destroy_temp_never_deletes_outside_temp_dirs(tmp_path):
    keep = tmp_path / "bukan-temp"
    keep.mkdir()
    (keep / "f").write_text("data")
    i = sw.Inst("pgsql", "18", str(keep / "data"), 1, "p", run=str(keep))
    sw.destroy_temp(i)
    assert (keep / "f").read_text() == "data"


def test_downgrade_detected_where_text_comparison_would_get_it_wrong():
    # "9" > "17" and "9.9" > "11.8" when compared as text; as numbers both are downgrades.
    assert any("menurunkan" in p for p in sw.preflight("pgsql", "9", 50 * GB, GB, ok_exists))
    assert any("menurunkan" in p for p in sw.preflight("mariadb", "9.9", 50 * GB, GB, ok_exists))
    # and "10.0" > "8.4" as numbers, but "10.0" < "8.4" as text: it must not count as a downgrade.
    assert not any("menurunkan" in p for p in sw.preflight("mysql", "10.0", 50 * GB, GB, ok_exists))


def test_pg_restore_stops_at_first_error_and_dump_uses_new_version_tools(tmp_path, monkeypatch):
    calls = []

    def fake(cmd, env=None, inp=None, check=True, timeout=900):
        calls.append(list(cmd))
        if cmd[0].endswith("pg_dump"):  # the real pg_dump writes an output file
            (tmp_path / "app1.dump").write_text("x")
        return type("R", (), {"stdout": "CREATE ROLE app1;\n", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(sw, "sh", fake)
    src, dst = sw.Inst("pgsql", "17", "/s", 1, "p"), sw.Inst("pgsql", "18", "/d", 2, "q")
    sw._migrate_pg(src, dst, tmp_path, {"databases": {"app1": {}}, "users": []})
    restore = next(c for c in calls if c[0].endswith("pg_restore"))
    assert "--exit-on-error" in restore and "--create" in restore
    # the dump tools use the binaries of the NEW version (PostgreSQL's official practice), not those of the old version
    assert all("postgresql@18" in c[0] for c in calls if c[0].split("/")[-1] in ("pg_dump", "pg_dumpall", "pg_restore"))
