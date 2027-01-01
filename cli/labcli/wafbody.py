"""macpanel waf body: what visitors send in the forms of a public site. Only noted (log) until the owner chooses to refuse what looks like an attack (block), for each site.

The settings are in guard.json next to those of the WAF; nginx gets them from public.py and the program that looks at the contents from formbox.py. No command here shows
what somebody sent: the program does not write that down, only the page, the name of the field, and which rule it was.
"""

import json
import os
import time

from labcli import attack, formbox, formset, public, waf
from labcli.core import die
from labcli.publicdomain import Problem

READ = 8 << 20  # of the log. logrotate.sh leaves as much in place
ORDER = 60  # seconds that a line may stand behind a later one: the requests are looked at side by side
KINDS = {"sqli", "xss", "rce", "lfi", "rfi", "php", "java", "scanner", "session", "upload", "protocol", "other"}
VERDICTS = {"log", "would", "block", "skip"}
SKIPPED = ("big", "fields", "busy", "encoded")


# ---------------------------------------------------------------- what the panel shows


def number(d, k):
    return d[k] if type(d.get(k)) is int and d[k] >= 0 else 0


def why_not():
    """(what the program says, why it does not look at anything: "", unused, missing, stopped, stuck or config)."""
    if not formbox.supported():
        return {}, "missing"
    if public.form_behind():
        return {}, "stopped"  # `_heal` brings the listeners back
    pages = public.pass_sites()
    if not pages and not public.form_sites():
        return {}, "unused"
    said, why = formbox.look()
    signs = said.get("pass") if isinstance(said.get("pass"), dict) else {}
    if not why and not waf.load()["attack"]["down"] and any(n not in signs for n in pages):
        return said, "stopped"  # for these visitors it is: nobody gets a pass, until `_heal`
    return said, why


def status(a):
    s = waf.load()
    said, why = why_not()
    sites = []
    for name in sorted({p.name.split(".conf")[0] for p in waf.site_files()} - public.DENY):
        x = s["body"]["sites"].get(name, {"allow": []})
        # now: what its public address does at this moment. Not the mode when a port is in use by another program, or without the program.
        row = {"site": name, "mode": x.get("mode", "log"), "now": public.form_now(name), "chosen": "mode" in x, "public": public.conf_path(name).exists()}
        sites.append({**row, "profile": public.form_profile(name), "allow": x["allow"]})
    skipped = said.get("skipped") if isinstance(said.get("skipped"), dict) else {}
    counts = {k: number(said, k) for k in ("checked", "blocked", "would")} | {"skipped": {k: number(skipped, k) for k in SKIPPED}, "dropped": number(said, "dropped")}
    d = {"running": not why, "why": why, "since": number(said, "started"), "limit": formset.LIMIT, "rules": str(said.get("crs") or "")[:40], "sites": sites, "counts": counts}
    d["attack"] = bool(public.pass_sites())  # it has to run for a site under attack, also when no forms are looked at
    if a.json:
        print(public.dump(d))
        return
    print("isi formulir: " + ("diperiksa" if d["running"] else why))
    for x in sites:
        print(f"{x['site']:40} {x['mode']:6} {'dipilih' if x['chosen'] else 'bawaan':8} {'publik' if x['public'] else ''}".rstrip())
        for y in x["allow"]:
            print(f"  diizinkan {y['page']}  {y['rule'] or 'semua'}  {y['field']}".rstrip())


def finding(line):
    """One line of the log as it was meant, or None. The program reads what strangers send, so what it wrote is not trusted either."""
    try:
        x = json.loads(line)
        hits = [
            {"id": r["id"], "k": r["k"] if r["k"] in KINDS else "other", "f": [f for f in r["f"] if f == "?" or formset.FIELD.fullmatch(f)][:5], "s": r["s"], "l": r.get("l") is True} for r in x["r"]
        ]
        row = {k: x[k] for k in ("t", "h", "i", "ip", "m", "u", "v", "n", "why")} | {"r": hits}
        numbers, texts = (row["t"], row["n"], *(y for h in hits for y in (h["id"], h["s"]))), [row[k] for k in ("h", "i", "ip", "m", "u", "why")]
    except (ValueError, TypeError, KeyError, RecursionError):
        return None
    good = all(type(n) is int for n in numbers) and all(type(v) is str and v.isprintable() and len(v) <= 2000 for v in texts)
    return row if good and row["v"] in VERDICTS and waf.SITE_RE.fullmatch(row["h"]) else None


def newest(path):
    """The lines of the log from the last one back."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - READ))
            lines = f.read().split(b"\n")
    except OSError:
        return []
    return reversed(lines[1:] if size > READ else lines)


def found(a):
    rows, more = [], False
    for line in newest(formbox.LOG):
        x = finding(line)
        if x and x["t"] < a.since:
            if x["t"] < a.since - ORDER:
                break
            continue
        if x and a.site in (None, x["h"]):
            if len(rows) == a.limit:
                more = True
                break
            rows.append(x)
    if a.json:
        print(public.dump({"rows": rows, "more": more}))
        return
    for x in rows:
        what = ", ".join(f"{h['id']} {h['k']} {'/'.join(h['f'])}".strip() for h in x["r"]) or x["why"]
        print(f"{time.strftime('%d-%m %H:%M', time.localtime(x['t']))}  {x['h']:20} {x['v']:6} {x['m']} {x['u']}  {what}")
    if not rows:
        print("tidak ada temuan")


# ---------------------------------------------------------------- what the owner chooses


def tell(name, why):
    if why:
        print(f"PERINGATAN: isi formulir di alamat publik belum diperiksa: {why}")
    elif not public.conf_path(name).exists():
        print(f"Berlaku begitu {name} dibuka ke publik")


def set_mode(a):
    waf.for_public(a.site)
    if a.mode != "off" and not formbox.supported():
        die(formbox.WHY["missing"])
    if a.mode == "block" and (port := public.listens_on(a.site)) and not public.inside_port(a.site, port):
        die(public.no_port(a.site, port))
    try:
        why = waf._choose(a.site, {}, a.mode)
    except Problem as e:
        die(str(e))
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
    down = public.look_at()
    if a.mode == "off":
        print(f"OK: isi formulir {a.site} tidak diperiksa")
    elif a.mode == "log":
        print(f"OK: isi formulir {a.site} diperiksa, dan yang mirip serangan hanya dicatat")
    else:
        print(f"OK: isi formulir {a.site} diperiksa, dan yang mirip serangan ditolak")
    tell(a.site, down)


def except_for(a):
    """allow and revoke. nginx has nothing to do with it; the program reads its settings again."""
    waf.for_public(a.site)
    try:
        new = formset.allowed({"rule": a.rule, "page": a.page, "field": a.field})
    except ValueError as e:
        die(str(e))
    with waf.locked():
        s = waf.load()
        x = s["body"]["sites"].setdefault(a.site, {"allow": []})
        old = x["allow"]
        if a.do == "revoke" and new not in old:
            die("itu tidak ada di daftar yang diizinkan")
        if a.do == "allow" and new in old:
            print("OK: itu sudah diizinkan")
            return
        if a.do == "allow" and len(old) >= formset.MAX_ALLOWED:
            die(f"paling banyak {formset.MAX_ALLOWED} izin per situs")
        x["allow"] = [*old, new] if a.do == "allow" else [y for y in old if y != new]
        if not x["allow"] and "mode" not in x:
            del s["body"]["sites"][a.site]
        if waf.damaged() or not waf.STATE.exists():
            if why := waf.apply(s):  # which keeps a copy of a damaged file
                die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
        else:
            waf.keep(s)
        why = public.look_at()
        if why == formbox.WHY["config"]:
            x["allow"] = old
            s["body"]["sites"][a.site] = x
            waf.keep(s)
            public.look_at()
            die(f"tidak diubah: {why}")
    if a.do == "revoke":
        print(f"OK: {new['page']} di {a.site} diperiksa lagi")
    elif not new["rule"]:
        print(f"OK: isi formulir {new['page']} di {a.site} tidak diperiksa lagi")
    else:
        print(f"OK: aturan {new['rule']} tidak dipakai lagi untuk {new['field'] or 'semua kolom'} di {new['page']} pada {a.site}")
    tell(a.site, why)


def heal(_):
    """The panel calls this when the program did not answer twice."""
    behind = public.form_behind()
    if behind and formbox.supported() and (why := public.renew()):
        die(f"isi formulir di alamat publik belum diperiksa: {why}")
    sites = public.form_sites()
    why = public.look_at(again=True) or (formbox.WHY["missing"] if behind and not formbox.supported() else "")
    held = attack.settle()  # before anything is told: visitors wait at the page that checks them
    if why and (sites or behind):
        die(f"isi formulir di alamat publik belum diperiksa: {why}")
    if held:
        die(f"halaman pemeriksa belum bisa dipasang, jadi hanya pembatas laju yang bekerja: {held}")
    print("OK: isi formulir di alamat publik diperiksa" if sites else "OK: tidak ada alamat publik yang isi formulirnya diperiksa")


def body_cmd(a):
    if a.do == "_serve":
        return formbox.serve()
    return {"status": status, "set": set_mode, "allow": except_for, "revoke": except_for, "found": found, "_heal": heal}[a.do](a)
