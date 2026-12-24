"""lab backup catchup: jalankan SATU backup terjadwal yang terlewat karena Mac dimatikan.

launchd mengejar StartCalendarInterval setelah tidur, tetapi tidak setelah Mac mati. LaunchAgent com.macminiops.backup-catchup dijalankan sekali
tiap login: menunggu layanan siap, bertanya "adakah slot yang sudah lewat dan belum dikerjakan?", lalu menjalankan backup.sh lewat aturan
jadwal yang sama (ENABLED, EVERY_DAYS). Hitungan slotnya sama dengan pembaruan otomatis (autosched): yang dibandingkan selalu slot TERBARU,
jadi seminggu mati menghasilkan satu backup, bukan tujuh.

Catatan (backup-catchup.json): `since` = kapan jadwal dinyalakan atau diubah; slot sebelum itu tidak dikejar. `done` = slot terakhir yang sudah
ditangani di sini, ditulis SEBELUM bekerja supaya mati listrik di tengah jalan tidak mengulangnya."""

import plistlib
import time

from labcli import autosched as sched
from labcli import autoupdate, backup, backupdest, launchd, update
from labcli.core import ENV, HOME, LABBIN, OPS, ROOT, UID, stream

LABEL = "com.macminiops.backup-catchup"
PLIST = HOME / "Library/LaunchAgents" / f"{LABEL}.plist"
STATE = HOME / ".config/macminiops/backup-catchup.json"
ATTEMPT = HOME / ".config/macminiops/backup-attempt"  # ditulis backup.sh begitu ia mulai bekerja


def agent_plist():
    log = str(HOME / "Library/Logs/macminiops-backup.log")
    return {
        "Label": LABEL,
        "ProgramArguments": launchd.via_panel("backup-catchup", [LABBIN, "backup", "catchup"]),
        "EnvironmentVariables": {"HOME": str(HOME), "PATH": ENV["PATH"], "MACPANEL_HOME": str(ROOT)},
        "RunAtLoad": True,
        "Nice": 10,
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }


def anchor(now=None):
    """Jadwal baru dinyalakan atau diubah: slot yang sudah lewat dianggap selesai."""
    st = backupdest.read_json(STATE)
    st["since"] = int(now or time.time())
    autoupdate._write(STATE, st)


def _number(path):
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return 0


def _time():
    """Jam jadwal "HH:MM" dari plist backup; "" bila tidak terpasang atau tidak terbaca."""
    try:
        c = plistlib.loads(backup.BK_PLIST.read_bytes())["StartCalendarInterval"]
        hhmm = f"{c['Hour']:02d}:{c['Minute']:02d}"
    except (*backupdest.PLIST_ERRORS, KeyError, TypeError):
        return ""
    return hhmm if sched.TIME_RE.match(hhmm) else ""


def missed(now):
    """Detik unix slot yang terlewat dan harus dikejar, atau 0."""
    from labcli import setup

    enabled, every = backup.bk_read_sched()
    hhmm = _time()
    if not enabled or not hhmm or setup.disabled(backup.BK_LABEL):
        return 0
    st = backupdest.read_json(STATE)
    since = st.get("since")
    if type(since) is not int or since > now + 3600:  # belum pernah dicatat, atau catatan dari "masa depan"
        anchor(now)
        return 0
    slot = sched.latest(dict(sched.DEFAULT, every="daily", time=hhmm), now)[1]
    last = update.backup_state()["last"]
    if slot <= max(since, st.get("done") or 0, _number(ATTEMPT), last):
        return 0
    return 0 if every > 1 and last > now - every * 86400 + 7200 else slot


def databases_down():
    """Mesin database yang seharusnya hidup tetapi belum menjawab (baru menyala). Yang di-Stop tidak ditunggu: ia tidak akan naik sendiri, dan backup.sh
    melewatinya (backup sebagian)."""
    from labcli import dbver, services, setup

    keys = setup.root_keys()
    down = [e for e in dbver.DEFAULTS if keys.get(setup.sw.ROOT_KEY[e]) and setup.data_dir(e, dbver.active(e)).is_dir() and not setup.answers(e)]
    return [e for e in down if not services.switched_off(services.BY_ID[dbver.SERVICE_ID[e]])]


def not_ready(last=False):
    """Alasan menunggu, "" bila backup bisa dimulai sekarang. last = percobaan terakhir: database yang tetap mati tidak menahan situs dan database lain."""
    st = update.backup_state()
    if not st["ok"]:
        return f"disk {st['loc']} belum terpasang"
    what = autoupdate.busy()
    if what:
        return f"pekerjaan lain sedang berjalan: {what}"
    down = [] if last else databases_down()
    return "database belum menjawab: " + ", ".join(down) if down else ""


def _say(msg):
    print(time.strftime("%F %T"), "backup terlewat:", msg, flush=True)


def run(sleep=time.sleep, now=time.time):
    """Satu kali per login. Diam bila tidak ada yang terlewat. Keadaan dibaca ulang tiap percobaan: jadwal bisa dimatikan atau backup dibuat selagi menunggu."""
    if not missed(now()):
        return 0
    sleep(sched.SETTLE)
    why = ""
    for i in range(sched.MAX_TRIES):
        if i:
            sleep(sched.RETRY)
        slot = missed(now())
        if not slot:
            return 0
        got = not_ready(last=i == sched.MAX_TRIES - 1)
        if not got:
            autoupdate._write(STATE, dict(backupdest.read_json(STATE), done=slot))
            _say(f"mengejar jadwal {time.strftime('%F %H:%M', time.localtime(slot))}")
            env = {k: v for k, v in ENV.items() if k not in ("BACKUP_FORCE", "BACKUP_ON_MOUNT")}
            return stream(["/bin/bash", str(OPS / "scripts/backup.sh")], env=env)
        if got != why:
            why = got
            _say(f"menunggu, {why}")
    autoupdate._write(STATE, dict(backupdest.read_json(STATE), done=slot))
    _say(f"dilepas sampai jadwal berikutnya, {why}")
    return 1


def install(lc):
    """Pasang ulang agen (dipanggil saat jadwal disimpan). Mengembalikan pesan galat, "" bila berhasil."""
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(agent_plist()))
    r = launchd.reload_job(lc, f"gui/{UID}", LABEL, PLIST)
    return (r.stderr or r.stdout).strip()[-200:] or "tanpa pesan" if r.returncode else ""
