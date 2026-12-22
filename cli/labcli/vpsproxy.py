"""Panduan "VPS sendiri": buat kunci khusus, tampilkan perintah untuk VPS, lalu cocokkan sidik jari sebelum menyimpan sumber.

Kunci privat dibuat oleh ssh-keygen dan tidak pernah dibaca di sini; yang dibaca hanya berkas .pub. Berkas yang sudah ada tidak pernah ditimpa.
Penyiapan yang belum selesai dicatat di pending.json supaya bisa dilanjutkan, dan hanya kunci dari penyiapan itu yang boleh dihapus.
"""

import json
import os
import re

from labcli import proxysrc as P
from labcli import vpsscript as V
from labcli.proxysrc import SourceError


def _check_id(sid):
    if not isinstance(sid, str) or not P.ID_RE.fullmatch(sid):
        raise SourceError("id: huruf kecil, angka, '-', 2-20 karakter, diawali huruf")
    if sid in P.KINDS and sid != "ssh":
        raise SourceError("id itu dicadangkan")
    return sid


def _pending(sid):
    p = P.load_pending().get(_check_id(sid))
    if not p:
        raise SourceError(f"tidak ada penyiapan VPS bernama '{sid}'")
    return p


def make_key(sid, run=None):
    """Kunci ed25519 baru tanpa passphrase. ssh-keygen sendiri yang membuat berkasnya dengan izin 0600."""
    key = P.managed_key(sid)
    pub = key.with_name(key.name + ".pub")
    if os.path.lexists(key) or os.path.lexists(pub):
        raise SourceError(f"berkas ~/.ssh/{key.name} sudah ada dan tidak akan ditimpa; pakai nama sumber lain")
    if not key.parent.is_dir():
        key.parent.mkdir(mode=0o700)
    r = (run or P._run)([P.KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", f"macpanel-proxy-{sid}", "-f", str(key)], input="")
    if r.returncode or not pub.is_file():
        raise SourceError("ssh-keygen gagal membuat kunci khusus")
    P.check_key_path(str(key))
    return key


def read_pub(sid):
    key = P.managed_key(sid)
    try:
        return V.check_pubkey(key.with_name(key.name + ".pub").read_text().strip())
    except OSError:
        raise SourceError("kunci publik untuk penyiapan ini hilang; buang penyiapannya lalu mulai lagi") from None


def prepare(sid, host, ssh_port=22, user=V.DEFAULT_USER, run=None):
    """Langkah 1. Diulang untuk nama yang sama = memperbaiki alamat atau port; kuncinya tetap."""
    _check_id(sid)
    rec = {"host": P.check_host(host), "ssh_port": P.check_port(ssh_port), "user": V.check_vps_user(user)}
    if sid in P.load()["sources"]:
        raise SourceError(f"sumber '{sid}' sudah ada")
    pend = P.load_pending()
    if sid not in pend:
        make_key(sid, run)
    P.save_pending({**pend, sid: rec})


def script(sid, lang="id"):
    """Perintah penyiapan dan pembatalan. Untuk sumber yang sudah jadi (dibuat lewat panduan) keduanya tetap bisa ditampilkan."""
    s = P.load()["sources"].get(_check_id(sid))
    rec = s if s and s.get("managed") else _pending(sid)
    return {
        "id": sid,
        "host": rec["host"],
        "ssh_port": rec["ssh_port"],
        "user": rec["user"],
        "setup": V.setup_script(rec["host"], read_pub(sid), rec["user"], lang),
        "undo": V.undo_script(rec["user"], lang),
    }


def finish(sid, line, run=None, sleep=None):
    """Langkah 3: panel memindai kunci host sendiri; hanya bila cocok dengan baris hasil dari VPS, sumber disimpan, dijalankan, dan diuji."""
    rec = _pending(sid)
    user, ports, fp = V.parse_result(line)
    if user != rec["user"]:
        raise SourceError("baris hasil ini untuk akun proxy yang berbeda; salin hasil dari perintah penyiapan ini")
    opts = {"host": rec["host"], "ssh_port": rec["ssh_port"], "user": user, "key": str(P.managed_key(sid)), "fingerprint": fp}
    try:
        P.add_source(sid, "ssh", opts, run=run, extra={"managed": True, "vps_ports": ports})
    except P.SilentHost:
        if ports and rec["ssh_port"] not in ports:
            raise SourceError(f"VPS tidak menjawab di port {rec['ssh_port']}, sedangkan sshd di sana memakai port {ports[0]}; perbaiki port SSH lalu coba lagi") from None
        raise
    pend = P.load_pending()
    pend.pop(sid, None)
    P.save_pending(pend)
    lines = [f"OK: sidik jari VPS cocok, sumber '{sid}' disimpan"]
    P.start_source(sid, run)
    return lines, lambda: P.bring_up(sid, run, sleep)


def cancel(sid):
    _pending(sid)
    P.drop_managed_key(sid)
    pend = P.load_pending()
    pend.pop(sid, None)
    P.save_pending(pend)


def vps_action(a):
    if a.vact == "prepare":
        prepare(a.id, a.host, a.ssh_port, a.user)
        print(f"OK: kunci khusus untuk '{a.id}' siap; lanjutkan dengan perintah untuk VPS")
    elif a.vact == "script":
        d = script(a.id, a.lang)
        print(json.dumps(d, ensure_ascii=False) if a.json else re.sub(r"\n$", "", d["undo" if a.undo else "setup"]))
    elif a.vact == "finish":
        lines, rest = finish(a.id, a.line)
        print("\n".join(lines), flush=True)
        print("\n".join(rest()))
    elif a.vact == "cancel":
        cancel(a.id)
        print(f"OK: penyiapan '{a.id}' dibuang, kunci khususnya dihapus dari Mac")
