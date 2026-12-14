"""lab clean large: daftar file besar di folder rumah. HANYA MEMBACA; tidak ada yang dihapus atau dipindah.

Prinsip:
- Ukuran = blok yang benar-benar terpakai (st_blocks*512), bukan ukuran semu, supaya file sparse (mis. disk VM) tidak menyesatkan.
- Symlink tidak diikuti. Library dan Tempat Sampah dilewati (data aplikasi dan sampah, bukan berkas pengguna). Folder di perangkat lain tidak dimasuki.
- Ada batas waktu; bila habis hasilnya ditandai tidak lengkap, bukan dianggap utuh. Folder yang ditolak macOS dilaporkan.
- Jalur ditampilkan relatif terhadap folder rumah (~/...). Hasil disimpan 0600 di ~/.config/macminiops/clean-large.json.
"""

import json
import os
import time
from pathlib import Path

from labcli.core import HOME

LARGE_FILE = HOME / ".config/macminiops/clean-large.json"
MIN_BYTES = 200 * 1000 * 1000
MAX_ROWS = 50
TIME_LIMIT = 60.0
SKIP_TOP = ("Library", ".Trash")
# Pustaka media yang dilindungi macOS (izin Photos/Music): membukanya memunculkan dialog izin dan menahan proses
# sampai dijawab. Isinya dikelola aplikasinya, bukan file yang Anda hapus manual, jadi dilewati.
SKIP_SUFFIX = (".photoslibrary", ".musiclibrary", ".tvlibrary", ".photolibrary", ".aplibrary", ".migratedphotolibrary")
# Batas keras: panggilan buka-folder yang tertahan (dialog izin, disk macet) tidak bisa dipotong oleh pengecekan waktu biasa.
HARD_LIMIT = 90.0


def _clean_name(rel):
    return "".join(c if c.isprintable() else "?" for c in rel)


def scan(home=None, min_bytes=MIN_BYTES, limit=TIME_LIMIT, max_rows=MAX_ROWS, now=None, clock=time.monotonic, state=None):
    """Hasil: dict(at, rows, total, dirs, unreadable, complete). Hanya membaca.
    state (opsional): dict yang diisi selama berjalan (rows, unreadable, dirs, cur) supaya scan_bounded bisa memakai hasil parsial."""
    home = Path(home or HOME)
    now = now if now is not None else time.time()
    t0 = clock()
    rows, unreadable, dirs, complete = [], [], 0, True
    if state is not None:
        state.update(rows=rows, unreadable=unreadable, dirs=0, cur=None, home=home, now=now)
    try:
        dev = os.stat(home).st_dev
    except OSError:
        return dict(at=int(now), rows=[], total=0, dirs=0, unreadable=[home.name], complete=False)
    stack = [home]
    while stack:
        if clock() - t0 > limit:
            complete = False
            break
        d = stack.pop()
        if state is not None:
            state["cur"], state["dirs"] = d, dirs
        try:
            it = list(os.scandir(d))
        except OSError:
            if d != home:
                unreadable.append(_clean_name(str(d.relative_to(home)).split(os.sep)[0]))
            else:
                unreadable.append(home.name)
            continue
        dirs += 1
        for e in it:
            try:
                if e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    if (d == home and e.name in SKIP_TOP) or e.name.lower().endswith(SKIP_SUFFIX):
                        continue
                    if e.stat(follow_symlinks=False).st_dev != dev:
                        continue
                    stack.append(Path(e.path))
                elif e.is_file(follow_symlinks=False):
                    st = e.stat(follow_symlinks=False)
                    size = st.st_blocks * 512
                    if size >= min_bytes:
                        rel = os.path.relpath(e.path, home)
                        rows.append(dict(path="~/" + _clean_name(rel), bytes=size, age_days=max(0, int((now - st.st_mtime) // 86400))))
            except OSError:
                continue
    return _result(rows, unreadable, dirs, complete, now, max_rows)


def _result(rows, unreadable, dirs, complete, now, max_rows=MAX_ROWS):
    rows = sorted(rows, key=lambda r: -r["bytes"])
    kept = rows[:max_rows]
    return dict(
        at=int(now),
        rows=kept,
        total=sum(r["bytes"] for r in kept),
        dirs=dirs,
        unreadable=sorted(set(unreadable)),
        complete=complete,
        truncated=len(rows) > max_rows,
    )


def scan_bounded(hard=HARD_LIMIT, **kw):
    """scan() di thread terpisah dengan batas keras. Bila thread tertahan (dialog izin macOS, disk macet), kembalikan
    hasil parsial bertanda complete=False plus folder yang tertahan, alih-alih menggantung tanpa batas.
    Pemanggil yang mendapat stuck harus keluar dengan os._exit (thread yang tertahan di syscall tidak bisa dihentikan)."""
    import threading

    st, box = {}, {}
    th = threading.Thread(target=lambda: box.setdefault("r", scan(state=st, **kw)), daemon=True)
    th.start()
    th.join(hard)
    if "r" in box:
        return box["r"]
    home, cur = st.get("home"), st.get("cur")
    d = _result(list(st.get("rows", [])), list(st.get("unreadable", [])), st.get("dirs", 0), False, st.get("now", time.time()), kw.get("max_rows", MAX_ROWS))
    if home is not None and cur is not None:
        try:
            d["stuck"] = "~/" + _clean_name(os.path.relpath(cur, home))
        except ValueError:
            d["stuck"] = _clean_name(str(cur))
    return d


def save(data, path=None):
    p = Path(path or LARGE_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def load(path=None):
    """Hasil terakhir atau None bila belum ada / rusak (jangan menebak)."""
    try:
        d = json.loads(Path(path or LARGE_FILE).read_text())
    except (OSError, ValueError):
        return None
    ok = isinstance(d, dict) and isinstance(d.get("rows"), list) and all(isinstance(r, dict) and isinstance(r.get("path"), str) and isinstance(r.get("bytes"), int) for r in d["rows"])
    return d if ok else None
