"""The script of the page for a site under attack (attackpage.py), run by node with a small stand-in for the browser. Without node these are left out."""

import hashlib
import json
import shutil
import subprocess

import pytest
from labcli import attackpage

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="needs node")

# The steps of a visit: each answer of the server is taken from `plan`, a pause only notes how long it was, and the page is opened again at most `max` times.
BROWSER = r"""
const { script, plan, cookies, storage, max } = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const out = { pauses: [], sent: [], loads: 0, said: [], button: false };
let jar = {}, kept = {}, now = 1e12;
Date.now = () => now;
const sleep = (f, ms) => { if (ms) { out.pauses.push(ms / 1000); now += ms; } if (out.pauses.length < 12) setImmediate(f); };
const visit = () => new Promise((end) => {
  out.loads++;
  const nodes = {};
  const el = (id) => nodes[id] ??= { id, hidden: id !== 's', get textContent() { return this.t ?? id; }, set textContent(t) { this.t = t; out.said.push(t); } };
  const document = { getElementById: el, get cookie() { return Object.entries(jar).map(([k, v]) => k + '=' + v).join('; '); }, set cookie(c) { if (/Max-Age=0/.test(c)) delete jar[c.split('=')[0]]; } };
  const box = { getItem: (k) => { if (!storage) throw new Error('no'); return kept[k] ?? null; }, setItem: (k, v) => { if (!storage) throw new Error('no'); kept[k] = v; }, removeItem: (k) => { delete kept[k]; } };
  const fetch = async (at, o = {}) => {
    const step = plan.length > 1 ? plan.shift() : plan[0];
    if (o.method === 'POST') out.sent.push(JSON.parse(o.body));
    if (step === 'net') throw new TypeError('network');
    if (o.method === 'POST' && step === 200 && cookies) jar.mp_seen = '1';
    return { status: step, ok: step === 200, json: async () => ({ c: '1798800000.0123456789abcdef0123456789abcdef', b: 9 }) };
  };
  const location = { reload: () => { if (out.loads < max) visit().then(end); else end(); } };
  new Function('document', 'sessionStorage', 'fetch', 'location', 'setTimeout', script)(document, box, fetch, location, sleep);
  out.nodes = nodes;
});
process.on('exit', () => { out.button = out.nodes.r ? !out.nodes.r.hidden : false; out.kept = kept; delete out.nodes; console.log(JSON.stringify(out)); });
visit();
"""


def run(plan, cookies=True, storage=True, most=1):
    r = subprocess.run([NODE, "-e", BROWSER], input=json.dumps(dict(script=attackpage.SCRIPT, plan=plan, cookies=cookies, storage=storage, max=most)), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and not r.stderr, r.stderr
    return json.loads(r.stdout)


def test_it_finds_the_answer():
    r = run([200])
    [x] = r["sent"]
    assert int.from_bytes(hashlib.sha256(f"{x['c']}:{x['n']}".encode()).digest()[:4], "big") >> 23 == 0 and r["said"] == [] and not r["button"]
    assert all(int.from_bytes(hashlib.sha256(f"{x['c']}:{n}".encode()).digest()[:4], "big") >> 23 for n in range(x["n"])), "the first one that fits, so its SHA-256 is right"


@pytest.mark.parametrize("bad", [429, 500, 502, 503, 403, "net"])
def test_it_tries_again_by_itself_with_longer_pauses(bad):
    r = run([bad] * 6 + [200])
    assert r["pauses"] == [1, 2, 4, 5, 5, 5] and len(r["sent"]) == 1 and set(r["said"]) == {"b"} and not r["button"]
    r = run([200, bad, 200])
    assert r["pauses"] == [1] and len(r["sent"]) == 2, "and when the answer is refused"


def test_a_browser_that_refuses_cookies_is_told_so_and_not_sent_round():
    for how in (dict(cookies=False), dict(storage=False)):
        r = run([200], **how, most=9)
        assert (r["loads"], r["pauses"], r["said"], r["button"]) == (1, [], ["c"], True), how


def test_a_page_that_comes_back_each_time_stops():
    r = run([200], most=9)
    assert r["loads"] == 4 and len(r["sent"]) == 3 and r["said"] == ["l"] and r["button"] and r["kept"] == {}, "the next one who opens it starts anew"


def test_when_the_mode_has_ended_in_the_meantime_the_site_opens():
    r = run([404])
    assert r["loads"] == 1 and r["sent"] == [] and r["said"] == [] and len(json.loads(r["kept"]["mp_check"])) == 1
