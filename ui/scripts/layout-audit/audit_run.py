# Audit of the panel layout: sign in to a test instance when needed, open every page at one screen width, run layout-audit.js, and add its findings to a JSON
# file. Runs through exec() in a browser-harness session that provides js(), cdp(), new_tab(), wait_for_load(). See README.md.
import time, json, os, re, hmac, hashlib, struct, base64

HERE = os.environ.get("LAYOUT_AUDIT_DIR", os.path.expanduser("~/MacPanel/server/panel/ui/scripts/layout-audit"))
A = open(os.path.join(HERE, "layout-audit.js")).read()
SITE = os.environ.get("LAYOUT_AUDIT_SITE", "toko")  # a site of the panel under test, for the tabs of one site
SITE_TABS = ["umum", "domain", "akses", "env", "trafik", "deploy", "cabang", "rewrite", "ssl", "publik", "halaman", "config", "antrean", "log"]
PAGES = ["ringkasan", "pantau", "analitik", "website", *(f"website/{SITE}/{t}" for t in SITE_TABS), "aplikasi", "database", "runtime", "docker",
         "tugas/worker", "tugas/job",
         "sistem/keamanan", "sistem/proses", "sistem/disk", "sistem/memori", "sistem/terpasang", "sistem/dns", "sistem/tailscale", "sistem/proxy",
         "backup", "backup/isi", "backup/bersihkan", "backup/repo", "backup/pulihkan", "pembaruan", "pembaruan/celah", "pembaruan/dukungan", "pembaruan/macpanel", "aktivitas",
         "pengaturan", "pengaturan/pemasangan", "keamanan", "waf", "waf/blokir", "waf/riwayat", "waf/situs", "pengguna", "profil", "dokumen"]
BASE = os.environ.get("LAYOUT_AUDIT_BASE", "http://127.0.0.1:9102/")
TEST_DIR = os.environ.get("LAYOUT_AUDIT_TEST_DIR", "/tmp/p-test")


def _totp(s):
    k = base64.b32decode(s + "=" * (-len(s) % 8))
    h = hmac.new(k, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


def _setv(sel, v):
    js(f"""(() => {{ const i=document.querySelector({sel!r}); const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set; s.call(i,{v!r}); i.dispatchEvent(new Event('input',{{bubbles:true}})); return 1 }})()""")


def ensure_login(user):
    if not str(js("location.href")).startswith(BASE):
        new_tab(BASE)
        wait_for_load()
        time.sleep(3)
    if js("!!document.querySelector('.app')"):
        return True
    pw = open(os.path.join(TEST_DIR, "pw")).read().strip()
    sec = re.search(r"^\s*([A-Z2-7]{16,})\s*$", open(os.path.join(TEST_DIR, "setup.txt")).read(), re.M).group(1)
    js("localStorage.setItem('panel-lang','id'); localStorage.setItem('panel-theme','dark'); localStorage.setItem('panel-skin','studio')")
    _setv("input:not([type=password])", user)
    _setv("input[type=password]", pw)
    js("document.querySelector('form').requestSubmit()")
    time.sleep(3)
    _setv("input", _totp(sec))
    js("document.querySelector('form').requestSubmit()")
    time.sleep(4)
    return js("!!document.querySelector('.app')")


def emulate(w, h, touch=None):
    """A width < 760 counts as a phone: a touch screen (pointer coarse, no hover) like Safari on an iPhone."""
    touch = w < 760 if touch is None else touch
    cdp("Emulation.setDeviceMetricsOverride", width=w, height=h, screenWidth=w, screenHeight=h, deviceScaleFactor=2 if touch else 1, mobile=touch)
    cdp("Emulation.setTouchEmulationEnabled", enabled=touch, maxTouchPoints=5)
    hv, pt = ("none", "coarse") if touch else ("hover", "fine")
    cdp("Emulation.setEmulatedMedia", features=[{"name": "hover", "value": hv}, {"name": "any-hover", "value": hv}, {"name": "pointer", "value": pt}, {"name": "any-pointer", "value": pt}])


def set_theme(theme):
    """Click the theme button in the top bar until data-theme matches (localStorage alone does not change the theme)."""
    for _ in range(4):
        if js("document.documentElement.dataset.theme") == theme:
            return True
        js("(() => { const b=[...document.querySelectorAll('button')].find(b => /^(Tema|Theme)/.test(b.getAttribute('aria-label')||'')); if (b) b.click(); return !!b })()")
        time.sleep(0.4)
    return False


def audit_width(w, h, out_path, user="uitesta", pages=PAGES, theme=None, touch=None):
    res = json.load(open(out_path)) if os.path.exists(out_path) else {}
    for p in pages:
        key = f"{w}:{theme}:{p}" if theme else f"{w}:{p}"
        if key in res and not any(str(x).startswith("ERR") for x in res[key]):
            continue
        for attempt in range(3):
            try:
                ensure_login(user)
                emulate(w, h, touch)
                if theme:
                    set_theme(theme)
                js(f"location.hash='#/{p}'")
                time.sleep(3)
                if not js("!!document.querySelector('.app')"):
                    raise RuntimeError("not a page of the panel")
                res[key] = js(A)
                break
            except Exception as e:
                res[key] = [f"ERR {str(e)[:80]}"]
                time.sleep(2)
        json.dump(res, open(out_path, "w"), ensure_ascii=False, indent=1)
    return {k: len(v) for k, v in res.items() if k.startswith(f"{w}:") and v}


def summarize(path):
    """Number of findings per kind (OVERLAP, OVERFLOW, ...), to compare the JSON from before and after."""
    from collections import Counter
    c = Counter(str(x).split(" ")[0] for v in json.load(open(path)).values() for x in v)
    return dict(sorted(c.items()))
