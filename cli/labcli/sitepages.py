"""macpanel pages: maintenance mode of a site and its own pages for 403, 404, 502 and 503. The pages themselves are in pages.py, the settings are kept by waf.py."""

import json
import sys

from labcli import pages, waf
from labcli.core import die


def of(state, name):
    return state["pages"].get(name, {"maint": False, "note": "", "html": {}})


def save(name, f):
    """Change the pages of one site; settings that say nothing are not kept."""

    def g(s):
        v = of(s, name)
        v = {**v, "html": dict(v["html"])}
        f(v)
        s["pages"].pop(name, None)
        if v["maint"] or v["note"] or v["html"]:
            s["pages"][name] = v

    waf.change(g)


def status(name, as_json):
    s = waf.load()
    names = [name] if name else sorted({p.name.split(".conf")[0] for p in waf.site_files()})
    if name:
        waf.known(name)
    rows = [{"name": n, "maint": (v := of(s, n))["maint"], "note": v["note"], "own": sorted(v["html"])} for n in names]
    if as_json:
        print(json.dumps({"sites": rows, "codes": list(pages.OWN_CODES), "peek": pages.PEEK, "max": pages.MAX_HTML}))
        return
    for r in rows:
        print(f"{r['name']:40} {'perawatan' if r['maint'] else '-':10} {','.join(r['own']) or '-'}")


def maintenance(a):
    waf.known(a.site)
    note = sys.stdin.read(4 * pages.MAX_NOTE) if a.note_stdin else a.note

    def f(v):
        v["maint"] = a.state == "on"
        if note is not None:
            v["note"] = pages.notice(note)

    save(a.site, f)
    print(f"OK: mode perawatan {a.site} {'dinyalakan' if a.state == 'on' else 'dimatikan'}")


def set_page(a):
    waf.known(a.site)
    try:
        text = pages.own_html(sys.stdin.read(pages.MAX_HTML * 2))
    except UnicodeDecodeError:
        die("isinya bukan HTML")
    except ValueError as e:
        die(str(e))
    save(a.site, lambda v: v["html"].update({a.code: text}))
    print(f"OK: halaman {a.code} milik {a.site} dipakai")


def show(a):
    waf.known(a.site)
    print(of(waf.load(), a.site)["html"].get(a.code, ""))


def reset(a):
    waf.known(a.site)
    save(a.site, lambda v: v["html"].pop(a.code, None))
    print(f"OK: halaman {a.code} milik {a.site} kembali ke bawaan")


def pages_cmd(a):
    if a.act == "status":
        return status(a.site, a.json)
    return {"maintenance": maintenance, "set": set_page, "show": show, "reset": reset}[a.act](a)
