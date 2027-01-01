"""The page that a visitor sees first while a site is under attack (`macpanel public attack`): its text, its script, and the header that lets nothing else run.

It looks like the other pages of nginx (pages.py) and uses their variables. The script gets a question from nginx, computes for a moment, sends the answer, and opens the
site again. It has a SHA-256 of its own: the one of the browser is not there over http, and is slower for thousands of short texts because each of them has to be waited
for.

Knows pages.py only.
"""

import base64
import hashlib
import html
import re

from labcli import pages

CHECK = "/.macpanel/check"  # where the script asks and answers
# id: (Indonesian, English). The script shows one of the hidden ones in the place of `s`, so that it is the same script in both languages.
SAY = {
    "h": ("Memeriksa browser Anda", "Checking your browser"),
    "s": ("Situs ini terbuka sendiri sesudah pemeriksaan selesai.", "This site opens by itself when the check is done."),
    "b": ("Pemeriksaannya belum berhasil, dan dicoba lagi sendiri.", "The check has not worked yet, and is tried again by itself."),
    "c": (
        "Browser Anda menolak cookie, jadi situs ini tidak bisa dibuka. Izinkan cookie untuk situs ini, lalu muat ulang.",
        "Your browser refuses cookies, so this site cannot be opened. Allow cookies for this site, then reload.",
    ),
    "l": (
        "Pemeriksaan sudah selesai, tetapi situs ini belum terbuka. Biasanya karena alamat internet Anda berganti terus. Matikan VPN atau ganti jaringan, lalu muat ulang.",
        "The check is done, but this site has not opened. Usually that is because your internet address keeps changing. Turn off your VPN or use another network, then reload.",
    ),
    "n": ("Nyalakan JavaScript di browser Anda, lalu muat ulang halaman ini.", "Turn on JavaScript in your browser, then reload this page."),
    "r": ("Muat ulang", "Reload"),
}
SHORT = "503\\nThis site checks browsers for now. Open it in a browser with JavaScript.\\nRequest: $mp_rid\\n"  # for what is no browser
CSS = pages.CSS + "[hidden]{display:none!important}"

JS = r"""
(async () => {
  const at = '/.macpanel/check', mark = 'mp_check', most = 3, within = 30000;
  const el = (id) => document.getElementById(id);
  const say = (id) => { el('s').textContent = el(id).textContent; };
  const stop = (id) => { say(id); el('r').hidden = false; return true; };
  const pause = (s) => new Promise((done) => setTimeout(done, s * 1000));

  // The first 32 bits of the SHA-256 of a text in ASCII.
  const K = [], H = [], part = (x) => ((x - Math.floor(x)) * 4294967296) | 0, turn = (x, n) => (x >>> n) | (x << (32 - n));
  for (let p = 2, i; K.length < 64; p++) {
    for (i = 2; p % i; i++);
    if (i < p) continue;
    if (H.length < 8) H.push(part(Math.sqrt(p)));
    K.push(part(Math.cbrt(p)));
  }
  const sha = (text) => {
    const n = text.length, w = new Int32Array(((n + 72) >> 6) * 16), m = new Int32Array(64);
    for (let i = 0; i < n; i++) w[i >> 2] |= text.charCodeAt(i) << (24 - (i % 4) * 8);
    w[n >> 2] |= 128 << (24 - (n % 4) * 8);
    w[w.length - 1] = n * 8;
    const s = Int32Array.from(H);
    for (let k = 0; k < w.length; k += 16) {
      let [a, b, c, d, e, f, g, h] = s;
      for (let i = 0; i < 64; i++) {
        if (i < 16) m[i] = w[k + i];
        else {
          const x = m[i - 15], y = m[i - 2];
          m[i] = m[i - 16] + m[i - 7] + (turn(x, 7) ^ turn(x, 18) ^ (x >>> 3)) + (turn(y, 17) ^ turn(y, 19) ^ (y >>> 10));
        }
        const t = (h + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + m[i]) | 0;
        const u = ((turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        h = g; g = f; f = e; e = (d + t) | 0; d = c; c = b; b = a; a = (t + u) | 0;
      }
      [a, b, c, d, e, f, g, h].forEach((x, i) => { s[i] += x; });
    }
    return s[0] >>> 0;
  };

  // When this page was passed lately. A page that comes back each time must not go round for ever.
  const passed = () => {
    let kept = [];
    try { kept = JSON.parse(sessionStorage.getItem(mark)) || []; } catch { /* nothing usable */ }
    return [].concat(kept).filter((t) => t <= Date.now() && Date.now() - t < within);
  };
  const open = () => {
    try { sessionStorage.setItem(mark, JSON.stringify([...passed(), Date.now()])); } catch { return stop('c'); }
    location.reload();
    return true;
  };
  const once = async () => {
    let r = await fetch(at, { cache: 'no-store' });
    if (r.status === 404) return open(); // nobody is checked any more
    if (!r.ok) return false;
    const q = await r.json();
    if (!q.c || !(q.b > 0)) return false;
    let n = 0;
    while (sha(q.c + ':' + n) >>> (32 - q.b)) if (++n % 4096 === 0) await pause(0);
    document.cookie = 'mp_seen=; Max-Age=0; Path=/';
    r = await fetch(at, { method: 'POST', body: JSON.stringify({ c: q.c, n }) });
    if (!r.ok) return false;
    return /(^|; )mp_seen=1/.test(document.cookie) ? open() : stop('c');
  };

  if (passed().length >= most) {
    try { sessionStorage.removeItem(mark); } catch { /* it was read a moment ago */ }
    stop('l');
    return;
  }
  for (let i = 0; ; i++) {
    try { if (await once()) return; } catch { /* no network, or no answer that can be read */ }
    say('b');
    await pause([1, 2, 4][i] || 5);
  }
})();
"""
SCRIPT = re.sub(r"\n\s*", "\n", re.sub(r"(?m)\s*// .*$", "", JS)).strip()


def digest(text):
    return f"'sha256-{base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()}'"


# Without the font of the other pages: it is half of them, nginx does not compress a 503, and a flood takes one along with every answer.
STYLE = CSS
# Nothing of the site, and nothing that is sent along with it. A frame of the site itself may show the page: it can have run out of its pass there.
# Without form-action: a browser applies it to a form that is sent again when this page reloads, and to where the site sends the visitor on after that.
POLICY = f"default-src 'none'; script-src {digest(SCRIPT)}; style-src {digest(STYLE)}; connect-src 'self'; base-uri 'none'; frame-ancestors 'self'"


def body(lang):
    t = {k: html.escape(v[lang]) for k, v in SAY.items()}
    return (
        f'<title>{t["h"]}</title></head><body><main><h1>{t["h"]}</h1><p id="s" role="status">{t["s"]}</p>'
        + "".join(f'<p id="{k}" hidden>{t[k]}</p>' for k in "bcl")
        + f'<a class="b" id="r" href="" hidden>{t["r"]}</a><noscript><p class="o">{t["n"]}</p></noscript>'
    )


def http_lines():
    """$mp_check_out: the page for a browser in its language, and a few words for everything else."""
    c = pages.Conf("mp_ct")
    head = pages.esc(pages.HEAD)
    style = c.text(f"<style>{STYLE}</style>")
    # data-cfasync: Cloudflare can put off every script of a site, with one of its own that is not allowed to run here.
    script = c.text(f'<script data-cfasync="false">{SCRIPT}</script>')
    c.map("$mp_lang", "mp_check_say", pages.esc(body(1)), [("id", pages.esc(body(0)))])
    c.map("$mp_want", "mp_check_out", SHORT, [("1", f"{head}{style}$mp_check_say{script}$mp_facts")])
    return c.lines
