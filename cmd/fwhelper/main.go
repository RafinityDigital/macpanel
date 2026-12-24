// Command fwhelper: helper root kecil untuk firewall MacPanel. Dijalankan sebagai root oleh LaunchDaemon; panel TIDAK memegang hak root.
// Lihat internal/fwhelper untuk model keamanannya. Hanya menerima perintah dari user yang tertulis di berkas konfigurasi milik root.
package main

import (
	"context"
	"flag"
	"fmt"
	"net"
	"os"
	"os/exec"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/RafinityDigital/macpanel/internal/fwhelper"
)

func runFixed(ctx context.Context, name string, args ...string) ([]byte, error) {
	return exec.CommandContext(ctx, name, args...).CombinedOutput()
}

// readUID membaca "uid=<angka>" dari berkas konfigurasi milik root.
func readUID(path string) (int, error) {
	st, err := os.Stat(path)
	if err != nil {
		return -1, err
	}
	if sys, ok := st.Sys().(*syscall.Stat_t); ok && (sys.Uid != 0 || st.Mode().Perm()&0o022 != 0) {
		return -1, fmt.Errorf("%s harus milik root dan tidak bisa ditulis orang lain", path)
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return -1, err
	}
	for _, ln := range strings.Split(string(b), "\n") {
		if v, ok := strings.CutPrefix(strings.TrimSpace(ln), "uid="); ok {
			return strconv.Atoi(v)
		}
	}
	return -1, fmt.Errorf("%s tidak memuat uid=", path)
}

func main() {
	sock := flag.String("socket", "/var/run/macminiops-fw.sock", "path socket")
	conf := flag.String("conf", "/etc/macminiops-fw.conf", "berkas konfigurasi milik root (uid=...)")
	flag.Parse()
	if os.Geteuid() != 0 {
		fmt.Fprintln(os.Stderr, "fwhelper harus berjalan sebagai root (LaunchDaemon)")
		os.Exit(1)
	}
	uid, err := readUID(*conf)
	if err != nil || uid < 1 {
		fmt.Fprintln(os.Stderr, "konfigurasi tidak valid:", err)
		os.Exit(1)
	}
	s := &fwhelper.Server{
		PortsFile: "/etc/macminiops-pf.ports", PendingFile: "/var/db/macminiops-fw.pending",
		Loader: "/usr/local/libexec/macminiops-pf-block", Pfctl: "/sbin/pfctl", Anchor: "macminiops-block",
		AllowUID: uid, Run: runFixed,
		TeardownCmds: [][]string{
			{"/sbin/pfctl", "-a", "macminiops-block", "-F", "rules"},
			{"/bin/launchctl", "bootout", "system/com.macminiops.pf-block"},
			{"/sbin/pfctl", "-f", "/etc/pf.conf"},
			{"/bin/launchctl", "bootout", "system/com.macminiops.fw-helper"}, // terakhir: mematikan proses ini
		},
		TeardownFiles: []string{
			"/Library/LaunchDaemons/com.macminiops.pf-block.plist", "/Library/LaunchDaemons/com.macminiops.fw-helper.plist",
			"/usr/local/libexec/macminiops-pf-block", "/usr/local/libexec/macminiops-fwhelper",
			"/etc/macminiops-pf.ports", "/etc/pf.anchors/macminiops-block", "/etc/pf.macminiops.conf", "/etc/macminiops-fw.conf", "/var/run/macminiops-fw.sock",
		},
	}
	_ = os.Remove(*sock)
	old := syscall.Umask(0o177)
	ln, err := net.Listen("unix", *sock)
	syscall.Umask(old)
	if err != nil {
		fmt.Fprintln(os.Stderr, "listen:", err)
		os.Exit(1)
	}
	if err := os.Chown(*sock, uid, 0); err != nil {
		fmt.Fprintln(os.Stderr, "chown:", err)
		os.Exit(1)
	}
	_ = os.Chmod(*sock, 0o600)
	s.Tick() // pulihkan perubahan kedaluwarsa yang tersisa dari sebelum restart
	go func() {
		for range time.Tick(2 * time.Second) {
			s.Tick()
		}
	}()
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGTERM, syscall.SIGINT)
	go func() { <-stop; _ = os.Remove(*sock); os.Exit(0) }()
	fmt.Println("fwhelper siap di", *sock, "untuk uid", uid)
	for {
		c, err := ln.Accept()
		if err != nil {
			time.Sleep(200 * time.Millisecond) // galat yang menetap (mis. berkas terbuka habis) tidak boleh memutar CPU
			continue
		}
		go s.Handle(c, fwhelper.PeerUID)
	}
}
