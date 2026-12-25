"""lab backup catchup: run ONE scheduled backup that was missed because the Mac was turned off.

launchd catches up on StartCalendarInterval after sleep, but not after the Mac was off. The LaunchAgent com.macminiops.backup-catchup runs once
at every login: it waits until the services are ready, asks "is there a slot that has passed and was not done?", and then runs backup.sh under the
same schedule rules (ENABLED, EVERY_DAYS). Slots are calculated as for automatic updates (autosched): the NEWEST slot is always the one compared,
so a week of being off leads to one backup, not seven.

The record (backup-catchup.json): `since` = when the schedule was turned on or changed; slots before that are not caught up. `done` = the last slot
that was handled here, written BEFORE the work so that a power cut halfway does not repeat it."""

import plistlib
import time

from labcli import autosched as sched
from labcli import autoupdate, backup, backupdest, launchd, update
from labcli.core import ENV, HOME, LABBIN, OPS, ROOT, UID, stream

LABEL = "com.macminiops.backup-catchup"
PLIST = HOME / "Library/LaunchAgents" / f"{LABEL}.plist"
STATE = HOME / ".config/macminiops/backup-catchup.json"
ATTEMPT = HOME / ".config/macminiops/backup-attempt"  # written by backup.sh as soon as it starts working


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
    """The schedule was just turned on or changed: slots that have passed count as done."""
    st = backupdest.read_json(STATE)
    st["since"] = int(now or time.time())
    autoupdate._write(STATE, st)


def _number(path):
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return 0


def _time():
    """The scheduled time "HH:MM" from the backup plist; "" when it is not installed or not readable."""
    try:
        c = plistlib.loads(backup.BK_PLIST.read_bytes())["StartCalendarInterval"]
        hhmm = f"{c['Hour']:02d}:{c['Minute']:02d}"
    except (*backupdest.PLIST_ERRORS, KeyError, TypeError):
        return ""
    return hhmm if sched.TIME_RE.match(hhmm) else ""


def missed(now):
    """Unix seconds of the missed slot that must be caught up, or 0."""
    from labcli import setup

    enabled, every = backup.bk_read_sched()
    hhmm = _time()
    if not enabled or not hhmm or setup.disabled(backup.BK_LABEL):
        return 0
    st = backupdest.read_json(STATE)
    since = st.get("since")
    if type(since) is not int or since > now + 3600:  # never recorded, or a record from the "future"
        anchor(now)
        return 0
    slot = sched.latest(dict(sched.DEFAULT, every="daily", time=hhmm), now)[1]
    last = update.backup_state()["last"]
    if slot <= max(since, st.get("done") or 0, _number(ATTEMPT), last):
        return 0
    return 0 if every > 1 and last > now - every * 86400 + 7200 else slot


def databases_down():
    """Database engines that should be running but do not answer yet (just started). One that was stopped with Stop is not waited for: it will not come up
    by itself, and backup.sh skips it (partial backup)."""
    from labcli import dbver, services, setup

    keys = setup.root_keys()
    down = [e for e in dbver.DEFAULTS if keys.get(setup.sw.ROOT_KEY[e]) and setup.data_dir(e, dbver.active(e)).is_dir() and not setup.answers(e)]
    return [e for e in down if not services.switched_off(services.BY_ID[dbver.SERVICE_ID[e]])]


def not_ready(last=False):
    """Reason to wait, "" when the backup can start now. last = last attempt: a database that stays off does not hold up the sites and other databases."""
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
    """Once per login. Silent when nothing was missed. The state is reread on every attempt: the schedule can be turned off or a backup made while waiting."""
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
    """Reinstall the agent (called when the schedule is saved). Returns the error message, "" on success."""
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(agent_plist()))
    r = launchd.reload_job(lc, f"gui/{UID}", LABEL, PLIST)
    return (r.stderr or r.stdout).strip()[-200:] or "tanpa pesan" if r.returncode else ""
