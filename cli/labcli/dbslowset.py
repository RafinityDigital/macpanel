"""macpanel db slow: show the slow queries of an engine, and turn the recording on or off or empty it. Reading is in dbslow.py, the log file of MySQL in dbslowlog.py.

Nothing here runs by itself. MariaDB is changed without a restart; PostgreSQL has to restart, because pg_stat_statements is loaded when it starts.
"""

import json
import os
import time
from pathlib import Path

from labcli import dbcfg, dbslow, dbslowlog, dbver
from labcli.core import die
from labcli.dbcore import my_run, pg_run

LIB = "pg_stat_statements"
WAIT = 180  # half seconds


def _state(eng):
    """The state now; stops when the engine cannot be changed at all."""
    d, name = dbslow.read(eng), dbver.LABEL[eng]
    if d["state"] in ("on", "off"):
        return d
    why = {
        "down": f"{name} sedang mati. Nyalakan dulu, lalu ulangi",
        "missing": f"{name} belum dipasang",
        "unsupported": f"{name} versi ini tidak bisa mencatat query lambat",
        "denied": f"MacPanel tidak bisa masuk ke {name} sebagai administrator",
    }
    if d["why"] == "file":
        die(f"log query lambat {name} tidak bisa dibaca")
    die(why.get(d["state"], f"query lambat {name} tidak bisa dibaca"))


def _refused(r):
    return (r.stderr or "").strip()[-200:] or f"kode {r.returncode}"


# ---------------------------------------------------------------- MariaDB


def _maria(on):
    if on and "FILE" not in my_run("SELECT @@global.log_output", ["-N"], eng="mariadb").stdout:
        die("log_output MariaDB diatur tanpa FILE di my.cnf Anda. Hapus baris itu dulu; tidak ada yang diubah")
    cur = dbcfg._kv_file(dbcfg.MARIADB_FILE, dbcfg.MYSQL_KEYS)
    cur["slow_query_log"] = "1" if on else "0"
    if on:
        cur["long_query_time"] = dbcfg.limit("mariadb")
    restore = dbcfg.write_settings("mariadb", dbcfg.MARIADB_FILE, cur)  # so that it is still like this after a restart
    sql = "SET GLOBAL slow_query_log=0;"
    if on:
        sql += f"SET GLOBAL slow_query_log_file='{dbcfg.MARIADB_SLOW}'; SET GLOBAL long_query_time={cur['long_query_time']}; SET GLOBAL slow_query_log=1;"
    r = my_run(sql, eng="mariadb")
    if r.returncode:
        restore()
        die(f"MariaDB menolak pengaturan ini: {_refused(r)}. Pengaturan sebelumnya dikembalikan")


# ---------------------------------------------------------------- PostgreSQL


def _loaded():
    """Libraries that the running server has loaded; None while it does not answer."""
    r = pg_run("SHOW shared_preload_libraries", ["-At", "-X"])
    return None if r.returncode else dbslow.libraries(r.stdout.strip())


def _wait(ok):
    for _ in range(WAIT):
        if ok(_loaded()):
            return True
        time.sleep(0.5)
    return False


def _pg_libraries(on):
    """Load or drop the library, with a restart. When the server does not come back like that, the old settings file is put back."""
    r = pg_run("SHOW data_directory", ["-At", "-X"])
    conf = Path(r.stdout.strip()) / "postgresql.auto.conf"  # the file that ALTER SYSTEM writes
    before = conf.read_text()
    libs = [x for x in _loaded() or [] if x != LIB] + ([LIB] if on else [])
    names = ", ".join("'" + x.replace("'", "''") + "'" for x in libs)
    r = pg_run(f"ALTER SYSTEM SET shared_preload_libraries = {names}" if libs else "ALTER SYSTEM RESET shared_preload_libraries")
    if r.returncode:
        die(f"PostgreSQL menolak pengaturan ini: {_refused(r)}. Tidak ada yang diubah")
    err = dbcfg._restart("pgsql", dbver.formula("pgsql"))
    if not err and _wait(lambda have: have is not None and (LIB in have) == on):
        return
    dbcfg._write(conf, before)
    again = dbcfg._restart("pgsql", dbver.formula("pgsql"))
    if again or not _wait(lambda have: have is not None):
        die("PostgreSQL tidak naik lagi. PERHATIAN: layanannya masih mati. Lihat lognya: macpanel service logs postgresql, lalu macpanel service start postgresql")
    if err:
        print(err)
    die("PostgreSQL tidak naik dengan pengaturan baru; dikembalikan")


def _pg(on, d):
    if on:
        if d["restart"]:
            _pg_libraries(True)
        # Commands such as CREATE ROLE are not recorded: their text can hold a password, and they are not what makes an app slow.
        r = pg_run(f"CREATE EXTENSION IF NOT EXISTS {LIB}; ALTER SYSTEM SET {LIB}.track_utility = off; SELECT pg_reload_conf();")
    else:
        r = pg_run(f"DROP EXTENSION IF EXISTS {LIB}; ALTER SYSTEM RESET {LIB}.track_utility;")
    if r.returncode:
        die(f"PostgreSQL menolak pengaturan ini: {_refused(r)}")
    if not on:
        _pg_libraries(False)


# ---------------------------------------------------------------- actions


def turn(eng, on):
    d, name = _state(eng), dbver.LABEL[eng]
    done = f"OK: query lambat {name} dicatat mulai sekarang" if on else f"OK: pencatatan query lambat {name} dimatikan"
    if (d["state"] == "on") == on:
        print(done)
        return
    if not d["can_on" if on else "can_off"]:
        die(f"pencatatan ini diatur di berkas pengaturan {name} Anda sendiri. Ubah di sana, lalu mulai ulang {name}")
    if eng == "mariadb":
        _maria(on)
    else:
        _pg(on, d)
    print(done)


def empty(eng):
    d, name = _state(eng), dbver.LABEL[eng]
    if eng == "mariadb":
        if d["items"] and not d["can_clear"]:
            die("log ini diatur di my.cnf Anda sendiri, jadi tidak dikosongkan dari sini")
        if Path(dbcfg.MARIADB_SLOW).exists():
            os.truncate(dbcfg.MARIADB_SLOW, 0)  # MariaDB appends, so it goes on at the start of the file
        for old in dbslow.archives():
            old.unlink(missing_ok=True)
    elif d["state"] == "on":
        r = my_run("TRUNCATE TABLE performance_schema.events_statements_summary_by_digest", eng=eng) if eng == "mysql" else pg_run(f"SELECT {LIB}_reset()")
        if r.returncode:
            die(f"daftar query lambat {name} tidak bisa dikosongkan: {_refused(r)}")
    print(f"OK: daftar query lambat {name} dikosongkan")


# ---------------------------------------------------------------- command


def _secs(ms):
    return f"{ms / 1000:.1f}".replace(".", ",") + " dtk" if ms >= 1000 else f"{ms:.0f} ms"


def _num(n):
    return f"{n:,}".replace(",", ".")


STATES = {
    "down": "mesinnya sedang mati",
    "missing": "belum dipasang",
    "denied": "tidak ada izin membaca",
    "unsupported": "versi mesin ini tidak bisa mencatat query lambat",
    "off": "belum dicatat",
}
HINTS = {
    "scan": "membaca jauh lebih banyak baris daripada yang dikirim; indeks di kolom WHERE atau JOIN biasanya membantu",
    "data": "membaca jauh lebih banyak data daripada yang dikirim; indeks di kolom WHERE atau JOIN biasanya membantu",
}


def show(d):
    print(f"{dbver.LABEL[d['engine']]}: " + (STATES.get(d["state"]) or f"query yang pernah lebih lama dari {_secs(d['threshold'] * 1000)}"))
    if d["can_on"]:
        print(f"  Nyalakan: macpanel db slow {d['engine']} on" + (" (mesin dimulai ulang)" if d["restart"] else ""))
    if d["state"] == "on" and not d["items"]:
        print("  belum ada query lambat")
    for i, r in enumerate(d["items"], 1):
        print(f"\n{i:>3}. {r['db']}  total {_secs(r['total_ms'])}, {_num(r['count'])} kali, rata-rata {_secs(r['avg_ms'])}, terlama {_secs(r['max_ms'])}")
        extra = [f"baris dibaca {_num(r['rows_read'])}" if r["rows_read"] is not None else "", time.strftime("terakhir %d/%m %H:%M", time.localtime(r["last"])) if r["last"] else ""]
        if any(extra):
            print("     " + ", ".join(filter(None, extra)))
        print("     " + ("(teks disembunyikan)" if r["hidden"] else r["text"]))
        if r["hint"]:
            print("     Saran: " + HINTS[r["hint"]])
    if d["more"]:
        print(f"\n  dan {d['more']} query lain")


def cmd_slow(a):
    eng, do = a.engine, getattr(a, "do", None)
    if do == "clear-log":
        if eng != "mysql":
            die(f"hanya MySQL yang punya berkas log sendiri. Untuk {dbver.LABEL[eng]}: macpanel db slow {eng} clear")
        dbslowlog.clear(dbcfg.MYSQL_SLOW, a.yes)
        return
    if not do:
        d = dbslow.read(eng)
        if d["state"] == "failed":
            die(f"query lambat {dbver.LABEL[eng]} tidak bisa dibaca")
        if getattr(a, "json", False):
            print(json.dumps(d, ensure_ascii=False))
        else:
            show(d)
        return
    if not a.yes and (do == "clear" or _state(eng)["restart"]):
        d, name = _state(eng), dbver.LABEL[eng]
        print(
            f"Daftar query lambat {name} dihapus dan tidak bisa dikembalikan."
            if do == "clear"
            else f"{name} dimulai ulang. Situs yang terputus sebentar: {', '.join(d['sites']) or 'tidak ada yang dikenali'}. Aplikasi lain yang memakainya juga terputus."
        )
        die("belum dijalankan; ulangi dengan --yes")
    if do == "clear":
        empty(eng)
    else:
        turn(eng, do == "on")
