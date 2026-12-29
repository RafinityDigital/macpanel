"""The `macpanel public _run` process with a fake cloudflared (shell script). No network, launchd or nginx."""

import signal
import time
import types

import pytest
from labcli import public


def test_address_is_announced_when_all_log_lines_arrive_at_once(tmp_path, monkeypatch):
    """cloudflared prints the address and "Registered" close together and then goes silent. readline pulls everything into Python's buffer and returns one
    line; select then waits for new output that never comes, so `macpanel public on` gave up although the tunnel was connected."""
    fake = tmp_path / "cloudflared"
    fake.write_text("#!/bin/sh\nprintf 'INF Requesting new quick Tunnel\\nINF |  https://contoh-uji.trycloudflare.com  |\\nINF Registered tunnel connection connIndex=0\\n'\nexec /bin/sleep 30\n")
    fake.chmod(0o755)
    monkeypatch.setattr(public, "CLOUDFLARED", str(fake))
    monkeypatch.setattr(public, "PUBLIC_DIR", tmp_path / "public")
    monkeypatch.setattr(public, "CONF_DIR", tmp_path / "conf")
    seen = []
    t0 = time.time()
    public.PUBLIC_DIR.mkdir()
    public.write_state("situs", {"port": 8450, "started": int(t0), "expires": int(t0) + 60, "url": ""})  # 1 minute = 3 seconds
    monkeypatch.setattr(public, "time", types.SimpleNamespace(time=lambda: t0 + (time.time() - t0) * 20, sleep=time.sleep, strftime=time.strftime))
    monkeypatch.setattr(public, "write_state", lambda name, st: st["url"] and seen.append(st["url"]))
    old = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
    try:
        with pytest.raises(SystemExit):
            public.run(types.SimpleNamespace(name="situs", port=8450))
    finally:
        signal.signal(signal.SIGTERM, old[0])
        signal.signal(signal.SIGINT, old[1])
    assert seen == ["https://contoh-uji.trycloudflare.com"]
