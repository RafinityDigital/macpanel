"""Catatan kecil per koneksi: hasil ukur terakhir ("check"), alasan gagal ("health"), dan waktu uji semua server ("sweep").

Ada di STATE, terpisah dari konfigurasi koneksi, dan boleh hilang kapan saja. IP disimpan sudah disamarkan.
"""

import json
import os

from labcli.core import HOME

STATE = HOME / ".config" / "macminiops" / "proxy-state"


def _file(kind, sid):
    return STATE / f"{kind}-{sid}.json"


def read(kind, sid):
    try:
        d = json.loads(_file(kind, sid).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write(kind, sid, d):
    """Gagal menulis tidak boleh menggagalkan status atau penjaga: catatan ini hanya pelengkap."""
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        os.chmod(STATE, 0o700)
        p = _file(kind, sid)
        tmp = p.with_suffix(f".{os.getpid()}.new")
        tmp.write_text(json.dumps(d))
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except OSError:
        pass


def forget(sid):
    for kind in ("conn", "check", "health", "sweep"):
        try:
            _file(kind, sid).unlink(missing_ok=True)
        except OSError:
            pass
