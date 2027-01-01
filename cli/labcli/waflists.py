"""macpanel waf lists: whether the lists of known bad addresses are used, which ones, and when they are downloaded. What they are is in badlists.py.

The choice is in guard.json. nginx gets one file that only these commands write, together with the rest of the WAF (waf.apply). Nothing is downloaded while the settings are
locked: that can take a minute, and the owner must be able to change something in the meantime, also to switch this off.
"""

import contextlib
import fcntl
import json
import time

from labcli import badlists, homeip, waf
from labcli.badlists import SOURCES, Unusable, lately
from labcli.core import die
from labcli.wafbody import newest

BUSY = "daftar alamat jahat sedang diunduh oleh perintah lain. Coba lagi sebentar lagi"
LAST = ("tried", "got")  # all that is kept of a source that is not used


def folder():
    return waf.DIR / badlists.FOLDER


def there(source):
    return (folder() / f"{source}.txt").exists()


def kept(source, record):
    """A source that was switched off a moment ago: its terms allow one download an hour, so the last one is used again."""
    return lately(int(time.time()), record["fetched"], badlists.HOUR) and bool(badlists.rows(folder(), source))


def clock(at):
    return time.strftime("%H.%M", time.localtime(at))


@contextlib.contextmanager
def alone():
    """One download at a time, so that no source is asked twice. False when another command is at it."""
    folder().mkdir(parents=True, exist_ok=True)
    with (folder() / ".lock").open("w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


# ---------------------------------------------------------------- downloads


def fetch(sources):
    """{source: (networks, when it was made, copyright), or Unusable}."""
    r, out = badlists.records(folder())["sources"], {}
    for x in sources:
        try:
            if lately(int(time.time()), r[x]["got"], badlists.HOUR):
                raise Unusable("wait", clock(r[x]["got"] + badlists.HOUR), reached=False)
            out[x] = badlists.download(x, waf.OWN, r[x]["count"] if there(x) else 0)
        except Unusable as e:
            out[x] = e
    return out


def failed(got):
    """What to tell about the sources that gave nothing."""
    out = []
    for x, e in got.items():
        if isinstance(e, Unusable):
            out.append(f"unduhan {SOURCES[x].title} gagal: {e.text()}")
    return out


def noted(record, new, now):
    """What is known about a source after it was asked."""
    if not isinstance(new, Unusable):
        nets, made, said = new
        return {"tried": now, "got": now, "fetched": now, "issued": made, "count": len(nets), "credit": said, "error": ""}
    if new.args[0] == "wait":  # nobody was asked
        return record
    return record | {"tried": now, "error": new.text()} | ({"got": now} if new.args[2] else {})


def put(f, text):
    """One file that nginx does not read."""
    part = f.with_name(f".{f.name}.tmp")
    try:
        waf.stage(part, text)
        part.replace(f)
    finally:
        part.unlink(missing_ok=True)


def settle(s, got, same):
    """Bring nginx and the files in line with the settings s and with what was downloaded. Called with the lock. (why nginx refuses, how many networks are refused now);
    when it refuses, everything stays as it was, apart from the note that the sources were asked. same: nothing in the settings changed that nginx knows of. Then it only
    loads a list that is another one, which is not so on most days: a reload ends the open connections of the sites."""
    d, now = folder(), int(time.time())
    r, used = badlists.records(d), s["lists"]["sources"] if s["lists"]["on"] else []
    parts, texts, notes, rest = {}, {}, {}, {x for x in SOURCES if x not in used and kept(x, r["sources"][x])}
    for x, old in r["sources"].items():
        new = noted(old, got[x], now) if x in got else old
        notes[x] = new if x in used or x in rest else badlists.EMPTY | {k: new[k] for k in LAST}
        if x in used and x in got and not isinstance(got[x], Unusable):
            parts[x] = got[x][0]
            texts[x] = badlists.stored(x, parts[x], new["issued"], new["credit"])
        elif x in used and lately(now, old["fetched"], badlists.GONE) and (nets := badlists.rows(d, x)):
            parts[x] = nets
    text, n = badlists.together(parts, {x: notes[x]["credit"] for x in parts}, waf.OWN)
    everything = d / badlists.ALL
    in_use = bool(parts) or bool(used) and everything.exists()  # also when it is empty now: http.conf names it
    d.mkdir(parents=True, exist_ok=True)
    if same and parts and everything.exists() and not torn() and everything.read_text() == text:
        waf.keep(s)
        why = ""
    else:
        why = waf.apply(s, listed=text if in_use else None)
    if why:
        for x, new in got.items():
            if not isinstance(new, Unusable):
                new = Unusable("nginx", why)
            r["sources"][x] = noted(r["sources"][x], new, now)
        put(d / badlists.RECORDS, json.dumps(r, indent=1))
        return why, 0
    for x, t in texts.items():
        put(d / f"{x}.txt", t)
    put(d / badlists.RECORDS, json.dumps(r | {"sources": notes}, indent=1))
    for x in SOURCES:
        if x not in parts and x not in rest:
            (d / f"{x}.txt").unlink(missing_ok=True)
    if not in_use:
        everything.unlink(missing_ok=True)  # only now: nginx does not read it anymore
    return "", n


def home(since=None):
    """What homeip.look() says, or None when that is known already. Somebody is about to be refused, or (since) a list has done that."""
    s, now = waf.load(), int(time.time())
    h = s["auto"]["home"]
    if not h["on"] or lately(now, h["at"], waf.HOME_FRESH) or (since is not None and not met(since)):
        return None
    return homeip.look()


def met(since):
    """Whether a list refused an address of IPv4 after that, according to the log. It could be the home, which has another address since the last time."""
    for line in newest(waf.LOG):
        if b'"v":"list"' not in line:
            continue
        try:
            x = json.loads(line)
            at, ip = float(x["t"]), str(x["ip"])
        except (ValueError, TypeError, KeyError, RecursionError):
            continue
        if at <= since:
            return False
        if ":" not in ip:
            return True
    return False


def finish(got, found, lists=None):
    """Use what was downloaded. lists: the choice that goes with it, otherwise the one that holds by now. Ends when nginx refuses; returns how many networks are refused."""
    with waf.locked():
        s = waf.load()
        old = waf.loaded(s)
        s["lists"] |= lists or {}
        waf.learn(s, int(time.time()), found)
        why, n = settle(s, got, waf.loaded(s) == old and not waf.damaged())
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
    return n


# ---------------------------------------------------------------- commands


def chosen(text):
    out = {x.strip() for x in text.split(",") if x.strip()}
    if not out:
        die("pilih sedikitnya satu sumber, atau matikan semuanya: macpanel waf lists set --off")
    for x in sorted(out - {*SOURCES}):
        die(f"sumber '{x}' tidak dikenal. Yang ada: {', '.join(SOURCES)}")
    return [x for x in SOURCES if x in out]


def choose(a):
    if a.on is None and a.sources is None:
        die("sebutkan --on, --off, atau --sources")
    was, sources = waf.load()["lists"], None if a.sources is None else chosen(a.sources)
    on, sources, used = was["on"] if a.on is None else a.on, sources or was["sources"], was["sources"] if was["on"] else []
    if not on:
        finish({}, None, {"on": False, "sources": sources})
        print("OK: daftar alamat jahat dimatikan, dan unduhannya dihapus sesudah satu jam" if a.on is False else "OK: pilihan sumber disimpan, dan dipakai begitu daftar alamat jahat dinyalakan")
        return
    with alone() as free:
        if not free:
            die(BUSY)
        r, more = badlists.records(folder())["sources"], [x for x in sources if x not in used]
        new = [x for x in sources if not there(x) or x in more and not kept(x, r[x])]
        got = fetch(new)
        why = failed(got)
        if why and len(why) == len(new):  # nothing of what was asked for came
            jot(got)
            die(f"{'tidak diubah' if was['on'] else 'tidak dinyalakan'}: {'; '.join(why)}")
        n = finish(got, home() if new or more else None, {"on": True, "sources": [x for x in sources if x in used or not isinstance(got.get(x), Unusable)]})
    print(f"OK: daftar alamat jahat menyala, {n} alamat dan rentang diblokir")
    warn(why)
    s = waf.load()
    if (new or more) and s["auto"]["home"]["on"] and all(":" in ip for ip in s["lists"]["home"]):  # a VPN on this Mac, or Cloudflare did not answer
        print("PERINGATAN: alamat internet rumah belum diketahui, jadi rumah Anda ikut ditolak bila alamatnya ada di daftar")


def warn(why):
    for x in why:
        print(f"PERINGATAN: {x}")


def jot(got):
    """Only write down that the sources were asked."""
    with waf.locked():
        r = badlists.records(folder())
        for x, new in got.items():
            r["sources"][x] = noted(r["sources"][x], new, int(time.time()))
        put(folder() / badlists.RECORDS, json.dumps(r, indent=1))


def renew():
    """The owner does not want to wait for the next time."""
    s = waf.load()
    if not s["lists"]["on"]:
        die("daftar alamat jahat sedang mati. Nyalakan dulu: macpanel waf lists set --on")
    with alone() as free:
        if not free:
            die(BUSY)
        r, now = badlists.records(folder())["sources"], int(time.time())
        ready = [x for x in s["lists"]["sources"] if not lately(now, r[x]["got"], badlists.HOUR)]
        if not ready:
            first = min(r[x]["got"] for x in s["lists"]["sources"]) + badlists.HOUR
            die(f"daftar alamat jahat baru saja diunduh, dan sumbernya hanya boleh diunduh sekali dalam satu jam. Coba lagi sesudah pukul {clock(first)}")
        got = fetch(ready)
        why = failed(got)
        n = finish(got, home() if len(why) < len(got) else None)
    if len(why) == len(got):
        die(f"daftar alamat jahat tidak diperbarui: {'; '.join(why)}")
    print(f"OK: daftar alamat jahat diperbarui, {n} alamat dan rentang diblokir")
    warn(why)


def torn():
    """Whether http.conf and the files do not go together, because somebody deleted or restored a part of them: nginx would refuse everything, or block nobody."""
    try:
        names = str(folder() / badlists.ALL) in (waf.DIR / "http.conf").read_text()
    except OSError:
        return False
    return names != (folder() / badlists.ALL).exists()


def due():
    """The panel calls this every half an hour. A source that cannot be reached is no failure here: that is in the status, and it is asked again in an hour."""
    s, now = waf.load(), int(time.time())
    if not s["lists"]["on"]:
        if any(folder().glob("[a-z]*.[ct]*")) and not waf.damaged():  # of a command that was cut off, or of an older version that did not know them
            finish({}, None)
        print("OK: daftar alamat jahat sedang mati")
        return
    if waf.damaged():
        die("pengaturan WAF rusak, jadi daftar alamat jahat tidak diperbarui. Simpan satu pengaturan WAF untuk memperbaikinya")
    with alone() as free:
        if not free:
            print("OK: daftar alamat jahat sedang diunduh oleh perintah lain")
            return
        r, used, asked = badlists.records(folder()), s["lists"]["sources"], s["auto"]["home"]["at"]
        got = fetch([x for x in used if badlists.due(now, badlists.when(r["sources"][x], there(x), r["shift"]))])
        why = failed(got)
        over = any(there(x) and not lately(now, r["sources"][x]["fetched"], badlists.GONE) for x in used)
        found = home(None if len(why) < len(got) else asked)
        if got or over or torn():
            finish(got, found)
        else:
            waf.change(lambda s: waf.learn(s, now, found), alone=True)
    new = len(got) - len(why)
    print("OK: daftar alamat jahat diperbarui" if new else "OK: belum waktunya memperbarui daftar alamat jahat" if not got else "OK: daftar alamat jahat yang lama tetap dipakai")
    warn(why)


def state():
    """What the panel shows."""
    s, r, now = waf.load()["lists"], badlists.records(folder()), int(time.time())
    rows, times = [], []
    for x, rec in r["sources"].items():
        used, have = x in s["sources"], there(x)
        live = rec if s["on"] and used else badlists.EMPTY | {"tried": rec["tried"]}
        rows.append(
            {
                "id": x,
                "used": used,
                "count": live["count"] if have else 0,
                "fetched": live["fetched"],
                "issued": live["issued"],
                "stale": s["on"] and used and rec["tried"] > 0 and not lately(now, rec["fetched"], badlists.STALE),
                "dropped": live["fetched"] > 0 and not have,
                "error": live["error"],
                "tried": live["tried"],
                "credit": live["credit"],
            }
        )
        if s["on"] and used:
            at = badlists.when(rec, have, r["shift"])
            times.append(now if badlists.due(now, at) else at)
    return {"on": s["on"], "sources": rows, "next": min(times, default=0)}


def status(a):
    d = state()
    if a.json:
        print(json.dumps(d))
        return
    day = lambda at: time.strftime("%d-%m %H:%M", time.localtime(at)) if at else "-"
    print(f"daftar alamat jahat: {'menyala' if d['on'] else 'mati'}")
    for x in d["sources"]:
        print(f"{SOURCES[x['id']].title:14} {'dipakai' if x['used'] else '-':8} {x['count']:6} {day(x['fetched']):12} {x['credit'] or x['error']}".rstrip())
        if x["credit"] and x["error"]:
            print(f"  {x['error']}")
    if d["next"]:
        print(f"berikutnya {day(d['next'])}")


def lists_cmd(a):
    if a.do == "update":
        return due() if a.due else renew()
    return {"status": status, "set": choose}[a.do](a)


def before(text):
    """Take over from the guard.json of a backup that the lists were on, unless they were used on this Mac already. The panel downloads them when it looks the next time.
    True when that was done."""
    try:
        x = json.loads(text)["lists"]
        sources = [k for k in SOURCES if k in x["sources"]]
        if x["on"] is not True or not sources:
            return False
    except (ValueError, TypeError, KeyError, RecursionError):
        return False
    with waf.locked():
        s = waf.load()
        if s["lists"]["on"] or s["damaged"] or not waf.STATE.exists() or (folder() / badlists.RECORDS).exists():
            return False
        s["lists"] = {"on": True, "sources": sources, "home": []}
        waf.keep(s)
    return True
