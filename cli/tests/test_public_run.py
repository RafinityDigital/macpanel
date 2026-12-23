"""Proses `lab public _run` dengan cloudflared tiruan (skrip shell). Tidak ada jaringan, launchd, atau nginx."""

import signal
import time
import types

import pytest
from labcli import public


def test_address_is_announced_when_all_log_lines_arrive_at_once(tmp_path, monkeypatch):
    """cloudflared mencetak alamat dan "Registered" berdekatan lalu diam. readline menarik semuanya ke buffer Python dan mengembalikan satu baris;
    select lalu menunggu keluaran baru yang tidak pernah datang, sehingga `lab public on` menyerah padahal tunnel tersambung."""
    fake = tmp_path / "cloudflared"
    fake.write_text("#!/bin/sh\nprintf 'INF Requesting new quick Tunnel\\nINF |  https://contoh-uji.trycloudflare.com  |\\nINF Registered tunnel connection connIndex=0\\n'\nexec /bin/sleep 30\n")
    fake.chmod(0o755)
    monkeypatch.setattr(public, "CLOUDFLARED", str(fake))
    monkeypatch.setattr(public, "PUBLIC_DIR", tmp_path / "public")
    monkeypatch.setattr(public, "CONF_DIR", tmp_path / "conf")
    seen = []
    t0 = time.time()
    monkeypatch.setattr(public, "time", types.SimpleNamespace(time=lambda: t0 + (time.time() - t0) * 20, sleep=time.sleep, strftime=time.strftime))
    monkeypatch.setattr(public, "write_state", lambda name, st: seen.append(st["url"]))
    old = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
    try:
        with pytest.raises(SystemExit):
            public.run(types.SimpleNamespace(name="situs", port=8450, ttl=1))  # 1 menit = 3 detik
    finally:
        signal.signal(signal.SIGTERM, old[0])
        signal.signal(signal.SIGINT, old[1])
    assert seen == ["https://contoh-uji.trycloudflare.com"]
