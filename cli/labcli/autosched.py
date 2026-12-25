"""Schedule calculation for automatic updates (pure: no files, network or processes).

A *slot* is one scheduled time, identified by how it is written in local time ("2026-12-27 04:00"). Only the last slot that was handled is
stored. The LaunchAgent wakes up every few minutes and asks: is there a slot that has passed and is newer than that one? Because the NEWEST
slot is always the one compared, five weeks of being off lead to one run, not five.

Why the written local time and not unix seconds: a change of time zone, or the hour that repeats when winter time begins, does not make the
same slot look new. Why not StartCalendarInterval: launchd catches up on it after sleep, but not after the Mac was turned off."""

import re
from datetime import datetime, timedelta

DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
EVERY = ("daily", "weekly")
MODES = ("install", "notify")
DEFAULT = {"enabled": False, "mode": "install", "every": "weekly", "day": "sun", "time": "04:00"}
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d\Z", re.ASCII)

SETTLE = 300  # seconds after login/start before it may run
LATE = 1800  # later than this after its time = a missed schedule that is being caught up
RETRY = 900  # pause between attempts while waiting
MAX_TRIES = 48  # about 12 hours of being on; after that it waits for the next schedule


def clean_config(raw):
    """The stored settings, filtered: a value outside the list goes back to the default, and only a real `true` turns it on."""
    raw = raw if isinstance(raw, dict) else {}
    c = dict(DEFAULT, enabled=raw.get("enabled") is True)
    for k, ok in (("mode", MODES), ("every", EVERY), ("day", DAYS)):
        if raw.get(k) in ok:
            c[k] = raw[k]
    if isinstance(raw.get("time"), str) and TIME_RE.match(raw["time"]):
        c["time"] = raw["time"]
    elif "time" in raw or any(k in raw and raw[k] != c[k] for k in ("mode", "every", "day")):
        c["enabled"] = False  # damaged file: do not install anything on a guessed schedule
    if any(k in raw and raw[k] != c[k] for k in ("mode", "every", "day")):
        c["enabled"] = False
    return c


def _slot(cfg, day):
    h, m = map(int, cfg["time"].split(":"))
    # A time that does not exist (start of summer time) is moved forward by .timestamp(); for a time that occurs twice the first one is used.
    return f"{day:%Y-%m-%d} {cfg['time']}", int(datetime(day.year, day.month, day.day, h, m).timestamp())


def _days(cfg, now, step):
    d = datetime.fromtimestamp(now).date()
    for i in range(9):
        x = d + timedelta(days=i * step)
        if cfg["every"] == "daily" or x.isoweekday() % 7 == DAYS.index(cfg["day"]):
            yield x


def latest(cfg, now):
    """(key, unix seconds) of the newest slot that has passed."""
    return next(s for s in (_slot(cfg, d) for d in _days(cfg, now, -1)) if s[1] <= now)


def upcoming(cfg, now, done_key=""):
    """(key, unix seconds) of the next slot that will run."""
    ahead = [s for s in (_slot(cfg, d) for d in _days(cfg, now, 1)) if s[1] > now]
    return next((s for s in ahead if s[0] > done_key), ahead[-1])


def anchor(cfg, now):
    """Used when it is turned on or the schedule changes: slots that have passed count as done, so there is no immediate "missed" run."""
    key, at = latest(cfg, now)
    return {"done_key": key, "done_at": at}


def due(cfg, st, now):
    """The slot that must run (key, unix seconds), or None. `st` is adjusted when the clock ran ahead and was corrected later."""
    if not isinstance(st.get("done_key"), str) or type(st.get("done_at")) is not int or st["done_at"] > now + 3600:
        st.update(anchor(cfg, now))  # no record, or a record from the "future": start from now, do not catch up
        return None
    key, at = latest(cfg, now)
    return (key, at) if key > st["done_key"] else None


def waiting(st, key, now):
    """True while this slot is waiting and it is not time to try again yet."""
    w = st.get("wait") or {}
    nxt = w.get("next", 0)
    return w.get("key") == key and now < nxt <= now + RETRY  # clock moved back: a `next` that is too far away is ignored


def note_wait(st, key, why, now, names=()):
    """Record one postponed attempt. True when the limit is used up (the slot is dropped until the next schedule)."""
    w = st.get("wait") or {}
    if w.get("key") != key:
        w = {"key": key, "since": now, "tries": 0}
    w.update(why=why, names=list(names)[:5], tries=w["tries"] + 1, next=now + RETRY)
    st["wait"] = w
    return w["tries"] >= MAX_TRIES
