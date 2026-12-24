"""Tes tidak boleh meninggalkan bekas di prosesnya. Pernah terjadi: satu tes membuat SIGTERM diabaikan, lalu 38 tes sesudahnya gagal karena proses yang mereka
mulai tidak bisa dihentikan. Hanya terlihat bila semua tes berjalan di satu proses, jadi tidak ketahuan saat dijalankan paralel."""

import os
import signal

import pytest
from labcli import undo


@pytest.mark.parametrize("putaran", [1, 2])
def test_signals_and_folder_are_put_back_for_the_next_test(putaran, tmp_path):
    """Putaran kedua melihat apa yang ditinggalkan putaran pertama."""
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL and signal.getsignal(signal.SIGHUP) is not signal.SIG_IGN
    assert "test_signals_and_folder" not in os.getcwd()
    undo.hold_signals()
    os.chdir(tmp_path)
