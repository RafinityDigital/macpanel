"""Guard for the translation of CLI texts that reach the panel's screen.

The UI translates Indonesian texts from `lab` by matching them against its dictionary (ui/src/serverText.ts): err.*, policy.* and lab.* for the reason of a
failure ("macpanel: <message>") and reasons in JSON, jobsum.* for the summary lines of a job (`OK:`, `GAGAL:`, `PERINGATAN:`, ...). A new message that is not
registered shows up in Indonesian in the English UI, so this test stays red until the message is added to
ui/src/i18n/locales/parts/lab.id.ts + lab.en.ts (or jobsum.id.ts + jobsum.en.ts for summary lines). Parts that vary are written as {name}.
"""

import ast
import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "cli/labcli"
PARTS = ROOT / "ui/src/i18n/locales/parts"

# Modules that translate their own output through --lang (t(id, en) or uninstall_en.py), and the short commands, which the panel never calls (both(id, en)).
OWN_LANG = {"panelcmd.py", "uninstall.py", "uninstall_en.py", "setup.py", "restore.py", "restorebox.py", "restoredb.py", "restoredrill.py", "restoreplan.py", "restorerun.py"}
# Errors that are caught inside their own module and never shown.
INTERNAL = {("regproxy.py", "OSError"), ("securedns.py", "ValueError"), ("clashyaml.py", "YamlError")}
NOT_TEXT = {"SystemExit", "KeyError", "StopIteration", "NotImplementedError"}
# Functions that return or collect reasons that are shown later (joined into die/raise, a summary line, or JSON that the UI renders).
REASONS = {
    "appproxy.py": {"app_set"},
    "backup.py": {"extras_remove", "bk_plan"},
    "backupdest.py": {"offsite_state"},
    "backupfolders.py": {"problem"},
    "dbrecover.py": {"diagnose", "drift", "recover"},
    "dbswitch.py": {"preflight", "diff"},
    "dbusers.py": {"cmd_root_passwd"},
    "dockerloc.py": {"_svc", "move"},
    "emergency.py": {"tell_nginx", "cut"},
    "dockerproxy.py": {"set_project"},
    "ext.py": {"ext_act"},
    "firewall.py": {"verify"},
    "gitrepo.py": {"limited", "clone", "lacking"},
    "hardware.py": {"_macmon", "hw_snapshot"},
    "install.py": {"clone_env", "clone_wp"},
    "isolate.py": {"state"},
    "netcheck.py": {"tailscale_status"},
    "pkg.py": {"why", "-"},
    "proxysrc.py": {"start_source", "stop_source", "remove_source", "install_tool"},
    "public.py": {"on", "login_job", "come_back", "no_port"},
    "publicdomain.py": {"condition"},
    "publictunnel.py": {"validate", "settle", "apply"},
    "redis.py": {"password_enable", "password_disable", "_rollback"},
    "tailscale.py": {"devices"},
    "waflists.py": {"failed"},
    "update.py": {"_skip_text", "one", "dry_run_read", "dry_run_diff", "abi_proof", "brew_upgrade", "restart_checked"},
    "warp.py": {"not_serving", "source_name", "_trace_once"},
}
SUMMARY = ("GAGAL pada langkah", "SEBAGIAN BERHASIL.", "PERINGATAN KERAS:", "PERINGATAN:", "PERINGATAN", "SELESAI:", "GAGAL:", "SARAN:", "OK:")
# Job log lines: print, or a wrapper around it. step(log, msg) in dbcut.py takes its log function as the first argument.
LOG_CALLS = {"print", "say", "log", "step"}
LOG_FIXED = 12  # same as LOG_FIXED in ui/src/serverText.ts: a reason printed as a plain line is recognized only when its fixed part is long enough
# Functions whose output never becomes a job log in the panel: lists and status for the terminal, plans that only appear without --yes, and LaunchAgent
# logs. A new function does NOT have to be registered here unless it really is one of these.
TERMINAL_ONLY = {
    "appenv.py": {"main"},  # goes to the log of the app
    "attack.py": {"status", "free"},  # free without --set; with it there is a summary
    "autoupdate.py": {"run_slot", "finish", "print_human", "auto_cmd"},
    "backupcatch.py": {"_say"},
    "db.py": {"cmd_list"},
    "dbcutdrv.py": {"cmd_switch"},
    "dbrecover.py": {"cmd_recover"},
    "dbslowlog.py": {"clear"},  # the line without --yes
    "dbslowset.py": {"show", "cmd_slow", "grant"},
    "dbswitch.py": {"cmd_rehearse"},
    "emergency.py": {"status"},
    "isolate.py": {"denied"},
    "mihomo.py": {"read_stdin"},
    "phpdefault.py": {"php_default"},
    "public.py": {"status", "domain_status", "login_job", "move_names", "tunnel"},
    "publictunnel.py": {"serve"},
    "regproxy.py": {"proxy_serve"},
    "selfupdate.py": {"show"},
    "sitepages.py": {"status", "show"},
    "taskhist.py": {"show"},
    "tailscale.py": {"tailscale_cmd", "_service_cmd", "plan_install", "plan_service"},
    "update.py": {"head", "check", "plan"},
    "publiccheck.py": {"check"},
    "waf.py": {"status", "try_rules"},
    "wafbody.py": {"status", "found"},
    "waflists.py": {"status"},
    "worker.py": {"row"},
}
# List lines for the terminal in functions that also run jobs (macpanel php list, macpanel app list, macpanel worker list).
LISTING = re.compile(r"fpm_socket=|JADWAL/CMD|\{\}(?:terpasang|belum)\{\}")
ID_WORDS = re.compile(
    r"\b(tidak|gagal|harus|sudah|belum|untuk|dengan|hanya|tanpa|atau|lewat|dulu|situs|berkas|pengguna|layanan|dihapus|terpasang|sedang|masih|yang"
    r"|dan|di|ke|dari|ada|baru|lama|menyala|dimatikan|dinyalakan|dipakai|perbarui|versi|menit|jam|hari|kunci|kata sandi|rusak|ditahan|sumber|tujuan"
    r"|kosong|daftar|salinan|cadangan|jalankan|periksa|mati|aktif|nonaktif|berjalan|berhenti|pasang|dihentikan|dikembalikan|terbaca|dikenal|itu"
    r"|butuh|lokasi|bisa|cukup|nama|mesin|sambungan|jawaban|sekarang|semua|pilih|menolak|menjawab|ikut|menaikkan|diketahui|pesan|harian|tiap)\b",
    re.I,
)
MAX_ALTS = 48
WORD_ARGS = {"term", "when", "state", "label"}  # same as WORD_ARGS in ui/src/serverText.ts
CUT = re.compile(r"(?:^|\s)(?:tidak|belum|bukan|sudah|sedang)$", re.I)  # same as CUT in ui/src/serverText.ts


# ---------- the dictionary, matched the same way as in ui/src/serverText.ts ----------


def dictionary(lang):
    out = {}
    for f in sorted(PARTS.glob(f"*.{lang}.ts")):
        for k, v in re.findall(r'^\s*("(?:[^"\\]|\\.)*"):\s*("(?:[^"\\]|\\.)*"),?\s*$', f.read_text(), re.M):
            out[json.loads(k)] = json.loads(v)
    return out


def index(words, *prefixes):
    exact, pats = {}, []
    for k, v in words.items():
        if not k.startswith(prefixes) or k.endswith(".one"):
            continue
        parts = re.split(r"\{\w+\}", v)
        if len(parts) == 1:
            exact.setdefault(v, k)
        else:
            pats.append((sum(map(len, parts)), re.compile(r"([\s\S]*?)".join(re.escape(p) for p in parts)), re.findall(r"\{(\w+)\}", v), k))
    pats.sort(key=lambda x: -x[0])  # most specific first
    return exact, pats, {k.removeprefix("job.word.") for k in words}


def find(idx, text, least=0):
    """(key, [(name, value)]) like matchServerText in the UI, or (None, []). The value of {term} must be a word registered in job.word.* (X1 = example)."""
    exact, pats, terms = idx
    if text in exact and len(text) >= least:
        return exact[text], []
    for fixed, rx, names, k in pats:
        if fixed >= least and (m := rx.fullmatch(text)):
            args = list(zip(names, m.groups()))
            if any(CUT.search(x) and not text.endswith(x) for _, x in args):
                continue
            if all(n != "term" or x in terms or re.fullmatch(r"X\d+", x) for n, x in args):
                return k, args
    return None, []


# ---------- texts in the source ----------


def constants(tree):
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            out[n.targets[0].id] = n.value.value
    return out


def shapes(n, names):
    """All text shapes of an expression; parts that vary = {}. The branches of `a if x else b` are expanded. None = there is no fixed part."""
    if isinstance(n, ast.Constant):
        return [n.value] if isinstance(n.value, str) else None
    if isinstance(n, (ast.IfExp, ast.BoolOp)):
        alts = [shapes(x, names) for x in ((n.body, n.orelse) if isinstance(n, ast.IfExp) else n.values)]
        return None if not any(alts) else [t for a in alts for t in a or ["{}"]]
    if isinstance(n, ast.JoinedStr):
        cols = [[v.value] if isinstance(v, ast.Constant) else shapes(v.value, names) or ["{}"] for v in n.values]
        return ["".join(x) for x in itertools.islice(itertools.product(*cols), MAX_ALTS)]
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = shapes(n.left, names), shapes(n.right, names)
        if a is None and b is None:
            return None
        return ["".join(x) for x in itertools.islice(itertools.product(a or ["{}"], b or ["{}"]), MAX_ALTS)]
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str):
        return [re.sub(r"%[-0-9.]*[a-z]", "{}", n.left.value)]
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("strip", "rstrip"):
        return shapes(n.func.value, names)
    if isinstance(n, ast.Call) and call_name(n.func) == "both":  # (id, en): the panel gets the Indonesian one
        return shapes(n.args[0], names)
    if isinstance(n, ast.Name) and n.id == "PROG":  # the panel calls it by this name
        return ["macpanel"]
    if isinstance(n, ast.Name):
        return [names[n.id]] if n.id in names else None
    if isinstance(n, ast.Attribute):
        return [names[n.attr]] if n.attr in names else None
    return None


def call_name(f):
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


class Texts(ast.NodeVisitor):
    """rows: (line, kind, text). kind: refuse (macpanel: ...), reason (a reason inside another text), sum (summary line)."""

    def __init__(self, file, tree, names):
        self.file, self.names, self.fn, self.rows, self.docs = file, names, "-", [], set()
        for n in ast.walk(tree):
            body = getattr(n, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                self.docs.add(id(body[0].value))
        self.visit(tree)

    def add(self, line, kind, texts):
        for t in dict.fromkeys(texts or ()):
            t = t.split("\n")[0].rstrip() if "\n" in t else t  # the following lines = output of a tool
            if re.search(r"[A-Za-z]{3}", re.sub(r"\{\}", " ", t)):
                self.rows.append((line, kind, t))

    def visit_FunctionDef(self, node):
        old, self.fn = self.fn, node.name
        self.generic_visit(node)
        self.fn = old

    def joined(self, args):
        cols = [shapes(a, self.names) or ["{}"] for a in args]
        return [" ".join(x) for x in itertools.islice(itertools.product(*cols), MAX_ALTS)]

    def visit_Call(self, node):
        name = call_name(node.func)
        if name == "die" and node.args:
            self.add(node.lineno, "refuse", shapes(node.args[0], self.names))
        elif name in ("print", "say") and node.args:
            texts = [t.strip() for t in self.joined(node.args)]
            self.add(node.lineno, "refuse", [t.removeprefix("macpanel:").strip() for t in texts if t.startswith("macpanel:")])
            self.add(node.lineno, "sum", [t for t in texts if t.startswith(SUMMARY)])
        elif name in ("append", "add") and self.fn in REASONS.get(self.file, ()):
            for a in node.args:
                self.add(node.lineno, "reason", shapes(a.elts[-1] if isinstance(a, ast.Tuple) else a, self.names))
        if self.fn not in TERMINAL_ONLY.get(self.file, ()):
            self.add(node.lineno, f"log {self.fn}", self.log_lines(name, node.args))
        self.generic_visit(node)

    def log_lines(self, name, args):
        if name == "sudo" and args:  # Runner.sudo(desc, argv) in firewall.py prints "- <desc>: sudo <argv>"
            return [f"- {t}: {{}}" for t in shapes(args[0], self.names) or ()]
        if name == "on_failure" and len(args) > 1:  # undo.on_failure(undo, note) prints its note
            return shapes(args[1], self.names)
        if name not in LOG_CALLS:
            return []
        args = args[1:] if name == "step" else args
        texts = [x.strip() for t in self.joined(args) for x in t.split("\n")] if args else []
        return [t for t in texts if not t.startswith((*SUMMARY, "macpanel:")) and not LISTING.search(t)]

    def visit_Raise(self, node):
        c = node.exc
        if isinstance(c, ast.Call) and c.args and call_name(c.func) not in NOT_TEXT and (self.file, call_name(c.func)) not in INTERNAL:
            # one word = a code (fail("busy")); its text is in a *_TEXT table
            self.add(node.lineno, "refuse", [t for t in shapes(c.args[0], self.names) or () if " " in t])
        self.generic_visit(node)

    def visit_Return(self, node):
        if self.fn in REASONS.get(self.file, ()) and node.value is not None:
            for v in node.value.elts if isinstance(node.value, (ast.Tuple, ast.List)) else [node.value]:
                self.add(node.lineno, "reason", [t for t in shapes(v, self.names) or () if ID_WORDS.search(t)])
        self.generic_visit(node)

    def visit_Assign(self, node):
        if self.fn in REASONS.get(self.file, ()) and self.fn != "-":
            for v in ast.walk(node.value) if isinstance(node.value, (ast.List, ast.Dict)) else [node.value]:
                if isinstance(v, (ast.Constant, ast.JoinedStr, ast.IfExp, ast.BoolOp)):
                    self.add(node.lineno, "reason", [t for t in shapes(v, self.names) or () if ID_WORDS.search(t) and " " in t.strip()])
        self.generic_visit(node)


def tables(tree):
    """Tables of code -> text at module level: WHY_TEXT, FETCH_TEXT, NEED, REASON, ..."""
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) and re.fullmatch(r"\w*(_TEXT|NEED|REASONS?|WHY)", getattr(n.targets[0], "id", "")):
            for v in n.value.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str) and " " in v.value:
                    yield v.lineno, re.sub(r"\{\w*\}", "{}", v.value)


def cli_texts(src=None):
    """[(file, line, kind, text)] from all modules and shell scripts (or from src = {name: code} to test the guard itself)."""
    mods = {p.name: ast.parse(p.read_text()) for p in sorted(LAB.glob("*.py"))} if src is None else {k: ast.parse(v) for k, v in src.items()}
    every = {}
    for tree in mods.values():
        every.update(constants(tree))
    out = []
    for f, tree in mods.items():
        if f in OWN_LANG:
            continue
        rows = Texts(f, tree, {**every, **constants(tree)}).rows + [(ln, "reason", t) for ln, t in tables(tree)]
        out += [(f, ln, kind, t) for ln, kind, t in rows]
    for f in ("backup.sh", "addsite.sh") if src is None else ():
        out += shell_texts(f, (ROOT / "cli" / f).read_text())
    return out


SH_VAR = re.compile(r"\$\([^()]*(?:\([^()]*\)[^()]*)*\)|\$\{[^{}]*\}|\$\w+")


def shell_texts(name, code):
    """Texts from shell scripts that the panel runs (backup.sh, addsite.sh): refusals, reasons in status files, and summary lines."""
    for i, line in enumerate(code.splitlines(), 1):
        quoted = r'"((?:[^"\\]|\\.)*)"'
        for kind, rx in (
            ("refuse", rf"echo {quoted}(?=.*\b(?:exit 1|return 1|stop))"),
            ("refuse", rf"\b(?:failloc|fail_off|stop) {quoted}"),
            ("refuse", rf"\b[A-Z]*ERR={quoted}"),
            ("refuse", r'"error":"([^"%]+)"'),
            ("sum", rf"echo {quoted}"),
        ):
            for m in re.finditer(rx, line):
                t = re.sub(r"\$\([^()]*$", "{}", SH_VAR.sub("{}", m[1]))  # $(... "x") is cut off at its first quote
                if t.startswith(SUMMARY) == (kind == "sum"):
                    yield name, i, kind, t
        if not re.search(r"\b(?:exit 1|return 1|stop)\b", line):  # those are refusals, already recorded above
            for m in re.finditer(rf"echo {quoted}", SH_VAR.sub("{}", line)):
                if not m[1].strip().startswith(SUMMARY):
                    yield name, i, "log -", m[1].strip()


def sample(t):
    n = itertools.count(1)
    return re.sub(r"\{\}", lambda _: f"X{next(n)}", t)


def summary_body(t):
    p = next(p for p in SUMMARY if t.startswith(p))
    return t[len(p) :].strip()


def vocabulary(words):
    return {x for v in words.values() for x in re.findall(r"[a-z]{3,}", re.sub(r"\{\w+\}", " ", v.lower()))}


def missing(texts, words, english=None):
    """Texts the UI does not know. Order and depth are the same as errMsgAt/sumText/logLine in ui/src/serverText.ts."""
    errs, sums, logs = index(words, "err.", "policy.", "lab."), index(words, "jobsum."), index(words, "joblog.")
    only_id = vocabulary(words) - vocabulary(english or {})  # words that exist only in the Indonesian dictionary

    def foreign(t):
        """A log line without a single Indonesian word (a step name, a command) is shown as it is."""
        return not ID_WORDS.search(t) and not only_id.intersection(re.findall(r"[a-z]{3,}", t.lower()))

    def word(name, x):
        return name in WORD_ARGS and f"job.word.{x}" in words or name == "steps" and all(f"job.word.{y}" in words or not ID_WORDS.search(y) for y in x.split(", "))

    def known(t, order, depth=0, least=0):
        """Known, and placeholder content that is an Indonesian sentence (a reason inside a reason) is known too."""
        key, args = next((hit for i in order if (hit := find(i, t, 0 if i is logs else least))[0]), (None, []))
        if not key:
            return 0 < depth < 3 and "; " in t and all(plain(x) or known(x, order, depth) for x in t.split("; "))
        return all(word(n, x) or plain(x) or known(x, (errs, sums, logs), depth + 1) for n, x in args)

    def plain(x):
        return not ID_WORDS.search(x)

    order = {"refuse": (errs,), "reason": (errs, sums), "sum": (sums, errs), "log": (logs, errs, sums)}
    out = set()
    for f, ln, kind, t in texts:
        x = sample(summary_body(t) if kind == "sum" else t)
        what = kind.split()[0]
        if what == "log" and foreign(re.sub(r"X\d+", " ", x)):
            continue
        if re.search(r"[A-Za-z]{3}", re.sub(r"X\d+", " ", x)) and not known(x, order[what], least=LOG_FIXED if what == "log" else 0):
            out.add(f"{f}:{ln} [{kind}] {t}")
    return sorted(out)


def stale(texts, words):
    both = index(words, "err.", "policy.", "lab."), index(words, "jobsum."), index(words, "joblog.")
    used = set()

    def note(t, depth=0):
        """Record the keys that match, also for the reasons inside their placeholders."""
        for i in both:
            key, args = find(i, t)
            used.add(key)
            for _, x in args if depth < 3 else ():
                note(x, depth + 1)

    for _, _, kind, x in texts:
        for t in {x, summary_body(x) if kind == "sum" else x}:
            note(sample(t))
    # the rest are fragments inside placeholders (cron column labels, field hints): it is enough that their fixed part is still written in the source
    src = "\n".join(p.read_text() for p in sorted(LAB.glob("*.py")))
    flat = re.sub(r"\{[^{}\n]*\}", "{}", re.sub(r'"\s*\n\s*[rbfu]*"', "", src)) + (ROOT / "internal/sites/siteconf.go").read_text()
    ours = {k: v for k, v in words.items() if k.startswith(("lab.", "jobsum.", "joblog.")) and not k.endswith(".one")}

    def written(v):
        """Still written in the source, whole or as fragments joined with ' dan '.join(...)."""
        t = re.sub(r"\{\w+\}", "{}", v).strip("{}")
        return t in flat or all(p.strip("{} ") in flat for p in t.split(" dan "))

    return [k for k, v in ours.items() if k not in used and not written(v)]


# ---------- tests ----------


def test_every_text_the_panel_can_show_is_in_the_dictionary():
    texts = cli_texts()
    assert len([t for t in texts if t[2][:3] != "log"]) > 700, "the scanner no longer finds the texts"
    gone = [m for m in missing(texts, dictionary("id"), dictionary("en")) if "[log " not in m]
    assert gone == [], "add them to ui/src/i18n/locales/parts/lab.id.ts and lab.en.ts"


def test_every_job_log_line_is_in_the_dictionary():
    """print or echo lines that go into the job log, apart from summary lines and refusals."""
    texts = [t for t in cli_texts() if t[2][:3] == "log"]
    assert len(texts) > 150, "the scanner no longer finds the lines"
    gone = missing(texts, dictionary("id"), dictionary("en"))
    where = "daftarkan di ui/src/i18n/locales/parts/joblog.id.ts dan joblog.en.ts (atau TERMINAL_ONLY bila tidak pernah menjadi pekerjaan):\n"
    assert not gone, where + "\n".join(gone)


def test_dictionary_entries_still_exist_in_the_source():
    """An entry whose text is gone from the CLI must be removed: old texts make people think the message still exists."""
    assert stale(cli_texts(), dictionary("id")) == []


def test_english_values_have_no_indonesian_left():
    bad = {k: v for k, v in dictionary("en").items() if k.startswith(("lab.", "jobsum.", "joblog.")) and ID_WORDS.search(re.sub(r"\{\w+\}", " ", v).replace("/di", ""))}
    assert bad == {}


def test_own_language_modules_wrap_every_refusal():
    """setup.py and restore*.py translate by themselves: a reason that is written directly must go through t(id, en)."""
    bad = []
    for f in sorted(OWN_LANG - {"uninstall.py", "uninstall_en.py"}):
        tree = ast.parse((LAB / f).read_text())
        for n in ast.walk(tree):
            c = n.exc if isinstance(n, ast.Raise) else n if isinstance(n, ast.Call) and call_name(n.func) == "die" else None
            if isinstance(c, ast.Call) and c.args and not (isinstance(c.args[0], ast.Call) and call_name(c.args[0].func) == "both"):
                bad += [f"{f}:{c.lineno} {t}" for t in shapes(c.args[0], {}) or () if ID_WORDS.search(t)]
    assert bad == []


def test_guards_can_fail():
    words = {"lab.x.a": "folder {a} tidak ada", "jobsum.b": "{n} situs dijeda"}
    src = {
        "contoh.py": '''
def f(x):
    """Dokumentasi yang tidak dihitung."""
    die(f"folder {x} tidak ada")
    die(f"folder {x} terkunci" + (" oleh Finder" if x else ""))
    print(f"OK: {x} situs dijeda")
    print("OK: semua beres", x)
    raise LabError("pesan baru")
    raise LabError("kode")
'''
    }
    assert [m.split(" ", 1)[1] for m in missing(cli_texts(src), words)] == [
        "[refuse] folder {} terkunci",
        "[refuse] folder {} terkunci oleh Finder",
        "[sum] OK: semua beres {}",
        "[refuse] pesan baru",
    ]
    words["jobsum.lama"] = "baris yang sudah {n} kali diganti"
    assert stale(cli_texts(src), words) == ["jobsum.lama"]


def test_the_job_log_guard_can_fail():
    words = {"joblog.x.a": "[1/2] menyiapkan {a}", "joblog.x.b": "- hapus berkas: {a}", "lab.x.c": "folder terkunci"}
    src = {
        "contoh.py": """
def kerja(run, x, log=print):
    print(f"[1/2] menyiapkan {x}")
    print("[2/2] menyalakan layanan")
    print("brew upgrade", x)
    log(f"  gagal dibaca: {x}\\n  dilanjutkan tanpa itu")
    run.sudo("hapus berkas", ["/bin/rm", x])
    run.sudo("pasang daemon", ["/bin/cp", x])
    with on_failure(lambda: None, "dibatalkan: folder baru dibersihkan"):
        pass
""",
        "worker.py": 'def row(x):\n    print("tidak terbaca", x)\n',  # TERMINAL_ONLY
    }
    assert [m.split(" ", 1)[1] for m in missing(cli_texts(src), words)] == [
        "[log kerja] [2/2] menyalakan layanan",
        "[log kerja] dilanjutkan tanpa itu",
        "[log kerja] gagal dibaca: {}",
        "[log kerja] - pasang daemon: {}",
        "[log kerja] dibatalkan: folder baru dibersihkan",
    ]
    words["joblog.x.lama"] = "langkah yang sudah {n} kali diganti"
    assert "joblog.x.lama" in stale(cli_texts(src), words)
