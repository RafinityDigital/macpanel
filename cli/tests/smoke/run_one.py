"""Jalankan satu perintah lab di dalam kotak pasir dengan sistem tiruan. Dipanggil oleh test_smoke_all_commands.py.

Semua subprocess diganti tiruan (rc=0, keluaran kosong), jaringan diblokir, sleep dipercepat. Lapisan kedua (sandbox-exec,
dipasang pemanggil) menolak penulisan di luar folder sementara dan exec program lain, jadi perintah yang lolos dari tiruan
pun tidak bisa mengubah sistem asli.
Keluar 0 = selesai/ditolak dengan pesan (die/argparse); 99 = crash Python (exception tak tertangani) + traceback di stderr.
"""

import os
import socket
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


class _P:
    returncode = 0
    pid = 4242
    stdout = None
    stderr = None
    stdin = None

    def __init__(self, *a, **kw):
        txt = kw.get("text") or kw.get("universal_newlines") or kw.get("encoding")
        self._empty = "" if txt else b""
        import io

        if kw.get("stdout") == subprocess.PIPE:
            self.stdout = io.StringIO("") if txt else io.BytesIO(b"")
        if kw.get("stderr") == subprocess.PIPE:
            self.stderr = io.StringIO("") if txt else io.BytesIO(b"")
        if kw.get("stdin") == subprocess.PIPE:
            self.stdin = io.StringIO() if txt else io.BytesIO()

    def communicate(self, *a, **kw):
        return self._empty, self._empty

    def wait(self, *a, **kw):
        return 0

    def poll(self):
        return 0

    def kill(self):
        pass

    terminate = kill

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _run(cmd, *a, **kw):
    txt = kw.get("text") or kw.get("universal_newlines") or kw.get("encoding")
    out = "" if txt else b""
    return subprocess.CompletedProcess(cmd, 0, out if kw.get("capture_output") or kw.get("stdout") else None, out if kw.get("capture_output") or kw.get("stderr") else None)


def _check_output(cmd, *a, **kw):
    return "" if (kw.get("text") or kw.get("universal_newlines") or kw.get("encoding")) else b""


def _no_net(*a, **kw):
    raise OSError("jaringan diblokir di uji asap")


subprocess.run = _run
subprocess.Popen = _P
subprocess.call = lambda *a, **kw: 0
subprocess.check_call = lambda *a, **kw: 0
subprocess.check_output = _check_output
os.system = lambda *a, **kw: 0
os.execv = os.execvp = os.execvpe = lambda *a, **kw: (_ for _ in ()).throw(OSError("exec diblokir"))
time.sleep = lambda s: None
socket.socket.connect = _no_net
socket.create_connection = _no_net
sys.stdin = open(os.devnull)  # prompt input() -> EOF, bukan menunggu

from labcli import cli  # noqa: E402

sys.argv = ["lab", *sys.argv[1:]]
try:
    cli.main()
except SystemExit:
    sys.exit(0)
except BaseException:  # noqa: BLE001
    traceback.print_exc()
    sys.exit(99)
sys.exit(0)
