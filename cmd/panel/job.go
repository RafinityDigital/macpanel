package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
)

// jobArgv: daftar tertutup pekerjaan terjadwal yang dijalankan LaunchAgent lewat biner panel. nil = tidak dikenal.
//
// macOS menilai izin baca disk eksternal dari program yang dijalankan launchd. /bin/bash dan python tidak punya izin itu dan ditolak tanpa
// pertanyaan, sedangkan panel sudah diizinkan pengguna. Jadi jadwal yang menyentuh lokasi backup dijalankan sebagai anak proses panel.
func jobArgv(root, name string) []string {
	scripts := filepath.Join(root, "server/scripts")
	switch name {
	case "backup", "backup-mount":
		return []string{"/bin/bash", filepath.Join(scripts, "backup.sh")}
	case "backup-catchup":
		return []string{filepath.Join(scripts, "lab"), "backup", "catchup"}
	case "auto-update":
		return []string{filepath.Join(scripts, "lab"), "update", "auto", "tick"}
	}
	return nil
}

// runJob menjalankan satu pekerjaan dan mengembalikan kode keluarnya. Anak proses, bukan exec: penggantian biner menghapus izin tadi.
func runJob(root, name string) int {
	argv := jobArgv(root, name)
	if argv == nil {
		fmt.Fprintln(os.Stderr, "panel:", tr("pekerjaan tidak dikenal:", "unknown job:"), name)
		return 2
	}
	c := exec.Command(argv[0], argv[1:]...)
	c.Stdin, c.Stdout, c.Stderr = nil, os.Stdout, os.Stderr
	err := c.Run()
	var ee *exec.ExitError
	if errors.As(err, &ee) {
		if ee.ExitCode() < 0 { // dihentikan sinyal
			return 1
		}
		return ee.ExitCode()
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "panel:", err)
		return 1
	}
	return 0
}
