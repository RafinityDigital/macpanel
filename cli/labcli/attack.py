"""macpanel public attack: for the time of a flood, every browser is checked before a public site opens, and every visitor is slowed down. Only the owner turns it on.

What nginx does is in attackset.py and the page in attackpage.py. This is the order of the work: first the program that signs the passes gets the new key and has to answer,
then nginx loads the page. Without the program nobody would get past that page, so then only the limits are loaded, and `macpanel waf body _heal`, which the panel calls
when the program is away, puts the page back later.
"""

import time

from labcli import attackset, formbox, public, waf
from labcli.core import die
from labcli.publicdomain import Problem

ANSWER_S = 5  # for the first question, after the program said that it has its settings


def clock(until):
    return time.strftime("%H:%M" if until - time.time() < 43200 else "%d-%m %H:%M", time.localtime(until))


def live():
    """{site: what its block says} while the mode is on."""
    return {n: m for n, m in public.attacks().items() if not attackset.over(m, time.time())}


def load(change, also=None):
    """Change the settings and the blocks in one step that nginx takes or refuses. also: {file: text}, or a function that gives it. Returns the reason when it refused."""
    with public.alone(), waf.locked():
        s = waf.load()
        change(s)
        return waf.apply(s, also=also() if callable(also) else also)


def refused(why):
    public.look_at()  # the keys of before
    die(f"nginx menolak, pengaturan lama dikembalikan: {why}")


def block(name, hold):
    """{file: text} for the block of this site, {} when it has none."""
    port = public.listens_on(name)
    text = public.rebuilt(name, port, hold=hold) if port else None
    return {public.conf_path(name): text} if text else {}


def signing(names):
    """ "" as soon as visitors of all these sites can get a pass, or why they cannot."""
    end = time.monotonic() + ANSWER_S
    while not all(map(formbox.signs, names)):
        if time.monotonic() > end:
            return formbox.WHY["stuck"]
        time.sleep(0.1)
    return ""


def on(a):
    name, now = a.site, int(time.time())
    waf.for_public(name)
    if not public.listens_on(name):
        die(f"situs ini tidak terbuka ke publik, jadi tidak ada yang perlu ditahan. Buka dulu: macpanel public on {name}")
    marks, secs = live(), attackset.LENGTHS[a.length]
    since = max(now, public.attacks().get(name, {"since": 0})["since"] + 1)  # another key each time, also twice in a second
    hold = {"since": since, "until": now + secs if secs else 0}
    mine = public.attacks(block(name, hold)).get(name)
    if not mine:
        die("situs ini tidak sedang terbuka ke publik")
    if not public.door_key() and (why := waf.install()):
        refused(why)
    wanted = {n: m for n, m in {**marks, name: mine}.items() if m["page"]}
    why = ""
    if wanted:
        why = formbox.follow(public.form_sites(), True, attackset.passes(wanted, public.door_key(), now)) or signing(wanted)

    def change(s):
        s["attack"]["down"] = (s["attack"]["down"] or now) if why else 0

    if bad := load(change, lambda: block(name, hold)):
        refused(bad)
    if not why:
        why = public.look_at()  # another command can have told it something else in the meantime
    print(f"OK: mode Sedang diserang menyala di {name} " + (f"sampai {clock(hold['until'])}" if secs else "sampai Anda matikan"))
    if not mine["page"]:
        print(
            f"PERINGATAN: {name} memakai tautan bertanda sendiri (secure_link), jadi hanya pembatas laju yang bekerja. "
            f"Untuk memakai halaman pemeriksa juga, tolak isi formulir yang mirip serangan: macpanel waf body set {name} block"
        )
    elif why:
        print(f"PERINGATAN: halaman pemeriksa belum bisa dipasang, jadi hanya pembatas laju yang bekerja: {why}")


def off(a):
    waf.for_public(a.site)
    was = a.site in live()
    if why := load(lambda s: None, lambda: block(a.site, {}) if a.site in public.attacks() else {}):
        refused(why)
    public.follow_forms()
    print(f"OK: mode Sedang diserang di {a.site} dimatikan" if was else f"OK: mode Sedang diserang di {a.site} memang tidak menyala")


def free(a):
    waf.for_public(a.site)
    of = lambda s: s["attack"]["sites"].get(a.site, {"since": 0, "until": 0, "free": []})
    if a.set is None:
        print("\n".join(of(waf.load())["free"]) or "tidak ada alamat yang dikecualikan")
        return
    try:
        pages = attackset.several([x for x in map(str.strip, a.set.split(",")) if x])
    except ValueError as e:
        die(str(e))
    with waf.locked():
        s = waf.load()
        x = of(s) | {"free": pages}
        s["attack"]["sites"].pop(a.site, None)
        if pages or x["since"]:
            s["attack"]["sites"][a.site] = x
        # Without the mode nginx has nothing to do with it. But only apply() keeps a copy of a damaged file, or makes the first one.
        why = waf.apply(s) if a.site in public.attacks() or waf.damaged() or not waf.STATE.exists() else waf.keep(s)
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
    if pages:
        print(f"OK: {len(pages)} alamat di {a.site} dikecualikan dari pemeriksaan browser")
    else:
        print(f"OK: tidak ada alamat di {a.site} yang dikecualikan dari pemeriksaan browser")


def tidy(_):
    """The panel calls this. nginx has ended the mode already; what is left are its lines, and the program when nothing else uses it."""
    if waf.damaged():
        die("pengaturan WAF rusak. Simpan satu pengaturan WAF untuk memperbaikinya")
    marks = public.attacks()
    gone = sorted({n for n in marks if n not in live()} | {n for n, x in waf.load()["attack"]["sites"].items() if x["since"] and n not in marks})
    if not gone:
        print("OK: tidak ada mode Sedang diserang yang lewat waktunya")
        return
    if why := load(lambda s: None, lambda: {f: t for n in gone if n in marks for f, t in block(n, {}).items()}):
        refused(why)
    public.follow_forms()
    print(f"OK: mode Sedang diserang berakhir di {', '.join(gone)}")


def settle():
    """After the program was started again, or was not: the page where visitors can get past it, only the limits where they cannot. "" or why they cannot."""
    names = [n for n, m in live().items() if m["page"]]
    if not names:
        return ""
    why = formbox.reason(formbox.look()[1]) or signing(names)
    with waf.locked():
        s = waf.load()
        if bool(s["attack"]["down"]) != bool(why):
            s["attack"]["down"] = int(time.time()) if why else 0
            if bad := waf.apply(s):
                return f"nginx menolak, pengaturan lama dikembalikan: {bad}"
    return why


def number(d, k):
    return d[k] if isinstance(d, dict) and type(d.get(k)) is int and d[k] >= 0 else None


def status(a):
    s, marks, now = waf.load(), public.attacks(), live()
    said, why = ({}, "") if not any(m["page"] for m in now.values()) else formbox.look() if formbox.supported() else ({}, "missing")
    down = s["attack"]["down"] if now else 0
    counts = said.get("pass") if isinstance(said.get("pass"), dict) else {}
    have = sorted({p.name.split(".conf")[0] for p in waf.site_files()} - public.DENY)
    if a.site:
        waf.for_public(a.site)
    rows = [
        {
            "site": n,
            "public": public.conf_path(n).exists(),
            "on": n in now,
            "since": marks.get(n, {"since": 0})["since"],
            "until": marks.get(n, {"until": 0})["until"],
            "page": n in now and now[n]["page"] and not down,  # false while it is on: only the limits work
            "free": s["attack"]["sites"].get(n, {"free": []})["free"],
            "asked": number(counts.get(n), "asked"),
            "passed": number(counts.get(n), "passed"),
        }
        for n in have
        if a.site in (None, n)
    ]
    if a.json:
        print(public.dump({"down": down, "why": why or ("stopped" if down else ""), "sites": rows}))
        return
    for x in rows:
        until = "mati" if not x["on"] else f"menyala sampai {clock(x['until'])}" if x["until"] else "menyala sampai dimatikan"
        print(f"{x['site']:40} {until}{'' if x['page'] or not x['on'] else ', hanya pembatas laju'}  {' '.join(x['free'])}".rstrip())


def attack(a):
    try:
        return {"status": status, "on": on, "off": off, "free": free, "_tidy": tidy}[a.do](a)
    except Problem as e:
        die(str(e))
