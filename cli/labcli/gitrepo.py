"""Git for sites: address rules, MacPanel's own deploy key, server fingerprints, and clones with a time and size limit.

A repository cloned by the panel never uses the Mac owner's SSH key, SSH agent, stored passwords, or ~/.gitconfig: only the key in
~/.config/macminiops/deploy. Older repositories set up by hand in Terminal keep using the account key until they are moved (`macpanel deploy use-key`).
"""

import base64
import contextlib
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time

from labcli.core import ENV, HOME, die, du_kb, sh

GIT = "/usr/bin/git"
DIR = HOME / ".config/macminiops/deploy"
KNOWN = DIR / "known_hosts"
MARK = "macpanel.deploykey"  # in .git/config of a repository that uses the deploy key; its value is the site name

# Same as gitHTTPS, gitSSH and gitBranch in internal/sites/source.go (checked by cli/tests/test_go_contract.py).
HOST = r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?"
HTTPS_RE = re.compile(rf"https://({HOST})(?::[0-9]{{1,5}})?/[A-Za-z0-9._~][A-Za-z0-9._~/-]{{0,250}}")
SSH_RE = re.compile(rf"git@({HOST}):[A-Za-z0-9._~/][A-Za-z0-9._~/-]{{0,250}}")
BRANCH_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}")

MAX_SECS = 20 * 60  # the panel stops its job after 30 minutes; the clone has to give up first so it can still clean up
PULL_SECS = 10 * 60
MAX_KB = 2 << 20  # 2 GB
KEEP_FREE_KB = 2 << 20
PROTOCOLS = "https:ssh"  # no ext::, file:// or git://, even if an address slips past the rules above
EXTRA = []  # extra `git -c` arguments; only the tests fill this in

# From the official pages: docs.github.com "GitHub's SSH key fingerprints" and docs.gitlab.com "GitLab.com settings".
OFFICIAL = {
    "github.com": {"+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU", "p2QAMXNIC1TJYWeIOttrVc98/R1BUFWu3/LiyKgUfQM", "uNiVztksCsDhcc0u9e8BujQXVUpKZIDTMczCvj3tD2s"},
    "gitlab.com": {"eUXGGm1YGsMAS7vkcx6JOJdOGHPem5gQp4taiCfCLB8", "HbW3g8zUjNSksFbqTiUWPWg2Bq1x8xdGUrliXFzSnUw", "ROQFvPThGrW4RuWLoL9tq9I9zJ42fK4XywyRtbOz/EQ"},
}


# ---------------------------------------------------------------- addresses


def check_url(u):
    """Host of a valid address; anything else stops here. The address itself is never printed: it may contain a token."""
    u = u or ""
    if re.match(r"[a-z+]+://[^/]*@", u, re.I) or re.search(r"[?&#]", u):
        die("alamat repositori memuat nama pengguna, kata sandi, atau token. Hapus bagian itu; untuk repositori privat pakai alamat git@host:path dan kunci deploy")
    m = HTTPS_RE.fullmatch(u) or SSH_RE.fullmatch(u)
    if not m or ".." in u:
        die("alamat repositori harus https://host/path atau git@host:path")
    return m.group(1).lower()


def is_ssh(u):
    return bool(SSH_RE.fullmatch(u or ""))


def check_branch(b):
    if not BRANCH_RE.fullmatch(b) or ".." in b or "//" in b or b.endswith(("/", ".lock", ".")):
        die("nama branch tidak valid")


# ---------------------------------------------------------------- keys


def key_file(site=None):
    """This site's own key if it was made (GitHub refuses one deploy key on two repositories), otherwise the shared key."""
    own = DIR / f"site-{site}"
    return own if site and own.exists() else DIR / "id_ed25519"


def public_key(site=None):
    """The public key, or "" when it has not been made yet."""
    p = key_file(site)
    if not p.exists():
        return ""
    pub = p.with_name(p.name + ".pub")
    if not pub.exists():
        r = sh(["/usr/bin/ssh-keygen", "-y", "-P", "", "-f", str(p)])
        if r.returncode:
            die("kunci deploy tidak terbaca: " + r.stderr.strip()[-200:])
        pub.write_text(r.stdout.strip() + " macpanel-deploy\n")
    return pub.read_text().strip()


def make_key(site=None):
    """Make a key once. An existing one is never replaced: its public half is already pasted into repositories."""
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    p = DIR / (f"site-{site}" if site else "id_ed25519")
    if p.exists():
        return False
    tmp = p.with_name(f".{p.name}.baru")
    for f in (tmp, tmp.with_name(tmp.name + ".pub")):
        f.unlink(missing_ok=True)
    r = sh(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"macpanel-deploy{'-' + site if site else ''}", "-f", str(tmp)], stdin=subprocess.DEVNULL)
    if r.returncode or not tmp.exists():
        die("gagal membuat kunci deploy: " + (r.stderr or r.stdout).strip()[-200:])
    os.chmod(tmp, 0o600)
    os.replace(tmp.with_name(tmp.name + ".pub"), p.with_name(p.name + ".pub"))
    os.replace(tmp, p)
    return True


def drop_key(site):
    for f in (DIR / f"site-{site}", DIR / f"site-{site}.pub"):
        f.unlink(missing_ok=True)


# ---------------------------------------------------------------- server fingerprints


def fingerprint(b64):
    return base64.b64encode(hashlib.sha256(base64.b64decode(b64)).digest()).decode().rstrip("=")


def known(host):
    """The fingerprint already accepted for this host, or ""."""
    try:
        rows = [ln.split() for ln in KNOWN.read_text().splitlines()]
    except OSError:
        return ""
    return next((fingerprint(r[2]) for r in rows if len(r) >= 3 and r[0] == host), "")


def scan(host):
    """(type, base64 key) of the SSH server on that host, strongest first."""
    r = sh(["/usr/bin/ssh-keyscan", "-T", "10", "-t", "ed25519,ecdsa,rsa", "--", host])
    rows = [ln.split() for ln in r.stdout.splitlines() if ln and not ln.startswith("#")]
    rows = [(x[1], x[2]) for x in rows if len(x) >= 3 and re.fullmatch(r"[a-z0-9-]+", x[1]) and re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", x[2])]
    if not rows:
        die(f"server SSH di {host} tidak menjawab; periksa alamatnya dan sambungan internet")
    return min(rows, key=lambda x: ("ed25519" not in x[0], "ecdsa" not in x[0]))


def host_info(host):
    """State of a host. One that was already accepted is not asked over the network again."""
    old = known(host)
    kind, key = ("", "") if old else scan(host)
    fp = old or fingerprint(key)
    return dict(host=host, known=bool(old), type=kind, fingerprint="SHA256:" + fp, official=fp in OFFICIAL[host] if host in OFFICIAL else None)


def accept(host, want):
    """Record a host key whose fingerprint a person has seen. Scanned again: what we record must be what was shown."""
    kind, key = scan(host)
    if "SHA256:" + fingerprint(key) != want:
        die(f"sidik jari {host} berbeda dari yang Anda setujui; tidak ada yang dicatat. Periksa lagi sebelum mengulang")
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    rows = [ln for ln in (KNOWN.read_text().splitlines() if KNOWN.exists() else []) if ln.split()[:1] != [host]]
    tmp = KNOWN.with_name(".known_hosts.baru")
    tmp.write_text("\n".join([*rows, f"{host} {kind} {key}"]) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, KNOWN)


def check_host(h):
    if not re.fullmatch(HOST, h or "") or ".." in h:
        die("nama server tidak valid")
    return h.lower()


# ---------------------------------------------------------------- running git


def ssh_command(site=None):
    opts = [
        "IdentitiesOnly=yes",
        "IdentityAgent=none",
        "BatchMode=yes",
        "StrictHostKeyChecking=yes",
        f'UserKnownHostsFile="{KNOWN}"',
        "GlobalKnownHostsFile=/dev/null",
        "ConnectTimeout=20",
        "ServerAliveInterval=15",
    ]
    return shlex.join(["ssh", "-F", "/dev/null", "-i", str(key_file(site)), *(x for o in opts for x in ("-o", o))])


def env(site=None):
    """A git environment cut off from the Mac owner's account: no ~/.gitconfig, credential helper, SSH agent, or LFS filter."""
    e = {k: v for k, v in ENV.items() if not k.startswith(("GIT_", "SSH_"))}
    return e | {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_ALLOW_PROTOCOL": PROTOCOLS,
        "GIT_SSH_COMMAND": ssh_command(site),
        "LC_ALL": "C",  # explain() reads git's messages
    }


# A stalled https download (under 1 KB/s for a minute) stops by itself; ssh has ServerAliveInterval for that.
SAFE = ("core.hooksPath=/dev/null", "core.fsmonitor=false", "submodule.recurse=false", "http.lowSpeedLimit=1000", "http.lowSpeedTime=60")


def argv(*args):
    return [GIT, *(x for c in (*SAFE, *EXTRA) for x in ("-c", c)), *args]


# Pattern in git's output -> cause and next step, checked in this order.
WHY = {
    r"Host key verification failed|REMOTE HOST IDENTIFICATION HAS CHANGED": "sidik jari server berbeda dari yang pernah diterima; bila penyedianya memang mengganti kunci, terima sidik jari barunya dulu",
    r"Permission denied \(|Permission denied, please try again": "server menolak kunci deploy. Tempel kunci publik MacPanel di pengaturan repositorinya (Deploy keys), lalu coba lagi",
    r"could not read Username|could not read Password|Authentication failed|terminal prompts disabled|HTTP 40[13]": "repositorinya privat atau alamatnya salah. Untuk repositori privat pakai alamat git@host:path dan kunci deploy",
    r"Remote branch .* not found|couldn't find remote ref": "cabang itu tidak ada di repositorinya",
    r"[Rr]epository .*not found|does not appear to be a git repository|does not exist|project you were looking for could not be found": "repositori tidak ditemukan, atau kunci deploy belum diberi akses ke sana",
    r"Could not resolve host": "nama server tidak ditemukan; periksa alamatnya dan sambungan internet",
    r"timed out|Connection refused|Failed to connect|unable to access|Network is unreachable|No route to host": "server tidak menjawab; periksa sambungan internet",
    r"early EOF|RPC failed|unexpected disconnect|Connection reset|hung up unexpectedly|closed by remote host": "sambungan terputus di tengah unduhan",
    r"No space left on device": "disk penuh",
    r"Not possible to fast-forward|Diverging branches": "riwayat di folder ini berbeda dengan di repositorinya; samakan dulu lewat Terminal",
    r"would be overwritten by merge|Your local changes": "ada berkas yang diubah langsung di folder ini dan ikut berubah di repositorinya; simpan atau batalkan dulu lewat Terminal",
}


def explain(out):
    """A cause the user can act on, from git's output; its last line when we do not recognise it."""
    for pat, why in WHY.items():
        if re.search(pat, out):
            return why
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", out) if ln.strip()]
    return (next((ln for ln in reversed(lines) if ln.startswith(("fatal:", "error:"))), lines[-1] if lines else "tanpa pesan"))[-200:]


def limited(cmd, folder, e, secs=None, kb=None, tick=1.0):
    """Run git with live output; stopped when it runs out of time or `folder` (None = not measured) grows past the size limit.
    Returns why it failed, "" on success."""
    secs, kb = secs or MAX_SECS, kb or MAX_KB
    sys.stdout.flush()
    p = subprocess.Popen(cmd, env=e, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tail = bytearray()

    def pump():
        while chunk := os.read(p.stdout.fileno(), 65536):
            tail.extend(chunk)
            del tail[:-8192]
            with contextlib.suppress(OSError):
                sys.stdout.write(chunk.decode(errors="replace"))
                sys.stdout.flush()

    t = threading.Thread(target=pump, daemon=True)
    t.start()
    why, end, size_at = "", time.monotonic() + secs, 0.0
    try:
        while p.poll() is None and not why:
            time.sleep(tick)
            if time.monotonic() > end:
                why = f"belum selesai setelah {secs // 60} menit, jadi dihentikan"
            elif folder and time.monotonic() > size_at:
                size_at = time.monotonic() + 5 * tick
                if (du_kb(folder) or 0) > kb:
                    why = f"repositorinya lebih besar dari {kb / (1 << 20):g} GB, jadi dihentikan"
    finally:
        if p.poll() is None:  # SIGTERM: git removes its own half-made clone and stops its ssh or index-pack child
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        t.join(timeout=5)
    return why or (explain(tail.decode(errors="replace")) if p.returncode else "")


def clone(url, dest, branch, site):
    """Clone into a folder that does not exist yet. Returns why it failed, "" on success. Submodules are not followed; hooks never run."""
    free = shutil.disk_usage(dest.parent).free // 1024
    if free < KEEP_FREE_KB + (100 << 10):
        return f"ruang disk tinggal {free / (1 << 20):.1f} GB; sisakan dulu sedikitnya {KEEP_FREE_KB >> 20} GB"
    cmd = argv("clone", "--progress", "--no-recurse-submodules", *([f"--branch={branch}"] if branch else []), "--", url, str(dest))
    why = limited(cmd, dest, env(site), kb=min(MAX_KB, free - KEEP_FREE_KB))
    if not why:
        mark(dest, site)
    return why


# ---------------------------------------------------------------- existing repositories


def config(d, *args):
    return sh([GIT, "-C", str(d), "config", "--local", *args])


def mark(d, site):
    """Mark this repository as using the deploy key of `site`; "" = back to the account key."""
    r = config(d, MARK, site) if site else config(d, "--unset-all", MARK)
    if site and r.returncode:
        die("gagal menyimpan pengaturan git: " + r.stderr.strip()[-200:])


def remote(d):
    """(host, path, ssh?) of remote origin without any credentials; ("", "", False) when missing or not recognised."""
    u = config(d, "--get", "remote.origin.url").stdout.strip()
    m = re.fullmatch(r"(?:ssh://)?(?:[^@/\s]+@)?([A-Za-z0-9.-]+)(?::\d+)?[:/]([A-Za-z0-9._~/-]+)", u) if not u.startswith("http") else None
    if m:
        return m.group(1).lower(), m.group(2).strip("/"), True
    m = re.fullmatch(r"https?://(?:[^@/\s]+@)?([A-Za-z0-9.-]+)(?::\d+)?/([A-Za-z0-9._~/-]+)", u)
    return (m.group(1).lower(), m.group(2).strip("/"), False) if m else ("", "", False)


def deploy_site(d):
    """Name of the site whose deploy key this repository uses; "" when it uses the Mac owner's account key."""
    v = config(d, "--get", MARK).stdout.strip()
    return v if re.fullmatch(r"[a-z0-9-]{1,40}", v) else ""


def lacking(host, site):
    """What this Mac still needs before it can open a private repository on `host`, "" when nothing.
    Both are gone after a reinstall: neither the key nor the accepted fingerprints are in the backup."""
    if not public_key(site):
        return "kunci deploy belum dibuat. Buat dulu (macpanel deploy key --create), lalu tempel di pengaturan repositorinya"
    if not known(host):
        return f"sidik jari server {host} belum diterima. Lihat dan cocokkan dulu: macpanel deploy host {host}"
    return ""


def access(d):
    """(environment, what is missing) to reach the remote of this repository: with the deploy key when it uses one, otherwise as the account of the owner."""
    site = deploy_site(d)
    if not site:
        e = {k: v for k, v in ENV.items() if not k.startswith("GIT_")}
        return e | {"GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes", "LC_ALL": "C"}, ""
    host, _, ssh = remote(d)
    return env(site), lacking(host, site) if ssh else ""


HEADS_SECS = 50  # below the limit of the panel for this question


def heads(d):
    """(default branch, {branch: commit}) as the server has them now. Read-only for this folder."""
    e, why = access(d)
    if why:
        die(why)
    try:
        r = subprocess.run(
            argv("-C", str(d), "ls-remote", "--symref", "origin", "HEAD", "refs/heads/*"),
            env=e,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="surrogateescape",
            timeout=HEADS_SECS,
        )
    except subprocess.TimeoutExpired:
        die("server Git tidak menjawab; periksa sambungan internet")
    if r.returncode:
        die(explain(r.stderr))
    first, found = "", {}
    for ln in r.stdout.splitlines():
        left, _, ref = ln.partition("\t")
        if left.startswith("ref: refs/heads/") and ref == "HEAD":
            first = left[len("ref: refs/heads/") :]
        elif ref.startswith("refs/heads/") and re.fullmatch(r"[0-9a-f]{40,64}", left):
            found[ref[len("refs/heads/") :]] = left
    return first, found


def fetch(d, branch):
    """Get the tip of one branch, also when its history was written anew. The folder itself does not change. Returns why it failed, "" on success."""
    e, why = access(d)
    ref = f"+refs/heads/{branch}:refs/remotes/origin/{branch}"
    return why or limited(argv("-C", str(d), "fetch", "--progress", "--no-tags", "--no-recurse-submodules", "origin", ref), None, e, secs=PULL_SECS)


def pull(d, site):
    """Pull with the deploy key. Returns why it failed, "" on success."""
    host, _, ssh = remote(d)
    return (ssh and lacking(host, site)) or limited(argv("-C", str(d), "pull", "--ff-only"), None, env(site), secs=PULL_SECS)
