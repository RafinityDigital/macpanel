package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/accounts"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/exposure"
	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/menubar"
	"github.com/RafinityDigital/macpanel/internal/netmon"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/tasks"
	"github.com/RafinityDigital/macpanel/internal/traffic"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/version"
)

func defaultDB() string {
	h, _ := os.UserHomeDir()
	return filepath.Join(h, ".config/macminiops/panel/panel.db")
}

func keychainLocked() error {
	return errors.New(tr("Keychain terkunci untuk sesi ini (SSH). Jalankan: ", "The Keychain is locked for this session (SSH). Run: ") + "security unlock-keychain ~/Library/Keychains/login.keychain-db")
}

// readKey reads the encryption key from the Keychain. A variable, so that tests never touch the Keychain of this machine.
var readKey = func(service string) ([]byte, error) {
	out, err := exec.Command("/usr/bin/security", "find-generic-password", "-a", "panel", "-s", service, "-w").Output()
	if err != nil {
		var ee *exec.ExitError
		if errors.As(err, &ee) && ee.ExitCode() == 36 {
			return nil, keychainLocked()
		}
		return nil, errors.New(tr("kunci tidak ada di Keychain (jalankan: panel init-key)", "the key is not in the Keychain (run: panel init-key)"))
	}
	return decodeHexKey(strings.TrimSpace(string(out)))
}

// exitKeyExists is the exit code of `panel init-key` when the key already exists: install.sh tells it apart from a failure without reading the text.
const exitKeyExists = 3

func keychainInit(service string) error {
	if _, err := readKey(service); err == nil {
		fmt.Fprintln(os.Stderr, "panel:", tr("kunci sudah ada, tidak ditimpa (menimpa membuat secret TOTP lama tak terbaca)", "the key already exists and was kept (replacing it would make the current 2FA secrets unreadable)"))
		os.Exit(exitKeyExists)
	}
	k := fmt.Sprintf("%x", crypto.RandBytes(32))
	err := exec.Command("/usr/bin/security", "add-generic-password", "-a", "panel", "-s", service, "-w", k).Run()
	var ee *exec.ExitError
	if errors.As(err, &ee) && ee.ExitCode() == 36 {
		return keychainLocked()
	}
	return err
}

func decodeHexKey(s string) ([]byte, error) {
	var b []byte
	if _, err := fmt.Sscanf(s, "%x", &b); err != nil || len(b) != 32 {
		return nil, errors.New(tr("kunci Keychain tidak valid", "the key in the Keychain is not valid"))
	}
	return b, nil
}

func fatal(m string) { fmt.Fprintln(os.Stderr, "panel:", m); os.Exit(1) }

// keepAnAdmin: the same guard as on the web side (internal/accounts). Without an active admin nobody can manage the panel from the browser.
func keepAnAdmin(st *store.Store, name string) {
	if st.GetUser(name) != nil && st.AdminsExcept(name) < 1 {
		fatal(tr("tidak boleh menyisakan nol admin aktif", "at least one active admin must remain"))
	}
}

func openDB(path string) *store.Store {
	st, err := store.OpenStore(path)
	if err != nil {
		fatal(err.Error())
	}
	return st
}

// nameRule is NameRE in words.
func nameRule() string {
	return tr("nama: 3-32 karakter, huruf kecil, angka, _ atau -, diawali huruf", "name: 3-32 characters, lowercase letters, digits, _ or -, starting with a letter")
}

// versionText is one line for a bug report.
func versionText() string {
	var more []string
	if version.Commit != "" {
		more = append(more, "commit "+version.Commit)
	}
	if version.Built > 0 {
		more = append(more, tr("dibangun ", "built ")+time.Unix(version.Built, 0).Format("2006-01-02 15:04"))
	}
	return strings.TrimSuffix("MacPanel "+version.Version+" ("+strings.Join(more, ", ")+")", " ()")
}

func main() {
	if len(os.Args) < 2 {
		fmt.Println(tr("pakai:", "usage:"), "panel serve | init-key | user add|remove|list|role|rename|passwd|2fa|disable|enable|reset | token create|list|revoke | settings get|set | audit verify | check-conf | job backup|backup-mount|backup-catchup|auto-update | inspect | version   [--lang id|en]")
		os.Exit(2)
	}
	if os.Args[1] == "inspect" {
		os.Exit(runInspect(os.Args[2:]))
	}
	fs := flag.NewFlagSet("panel", flag.ExitOnError)
	dbPath := fs.String("db", defaultDB(), tr("path database", "path of the database"))
	svc := fs.String("key-service", "panel-totp-key", tr("nama item Keychain", "name of the Keychain item"))
	addr := fs.String("addr", "127.0.0.1:9100", tr("alamat listen (harus loopback)", "listen address (loopback only)"))
	origin := fs.String("origin", "", tr("origin yang diizinkan, dipisah koma; kosong = https://panel.<akhiran domain lokal>", "allowed origins, comma-separated; empty = https://panel.<local domain suffix>"))
	uiDir := fs.String("ui", filepath.Join(rootDir(), "server/panel/ui/dist"), tr("folder hasil build UI", "folder of the built UI"))
	stdin := fs.Bool("password-stdin", false, tr("baca password dari stdin (otomasi/tes)", "read the password from stdin (automation/tests)"))
	role := fs.String("role", "admin", tr("peran user: admin atau viewer (hanya-baca); peran lain dipilih di menu Pengguna", "role of the user: admin or viewer (read-only); other roles are chosen on the Users page"))
	tname := fs.String("name", "", tr("nama token (panel token create)", "name of the token (panel token create)"))
	scope := fs.String("scope", "", tr("tingkat token: read|operate|full", "scope of the token: read|operate|full"))
	days := fs.Int("days", 0, tr("masa berlaku token (hari, bawaan 90)", "how long the token is valid (days, default 90)"))
	hookAddr := fs.String("hook-addr", "", tr("alamat listen penerima webhook (loopback), kosong = nonaktif", "listen address of the webhook receiver (loopback), empty = off"))
	fs.Func("lang", tr("bahasa keluaran: id atau en (bawaan: MACPANEL_LANG, lalu id)", "output language: id or en (default: MACPANEL_LANG, then id)"), func(v string) error {
		if v != "id" && v != "en" {
			return errors.New("id | en")
		}
		lang = v
		return nil
	})
	cmd, rest := os.Args[1], os.Args[2:]
	sub := ""
	if (cmd == "user" || cmd == "audit" || cmd == "token" || cmd == "settings") && len(rest) > 0 {
		sub, rest = rest[0], rest[1:]
	}
	// the positional argument (name) may come before the flags
	var pos []string
	for len(rest) > 0 && !strings.HasPrefix(rest[0], "-") {
		pos, rest = append(pos, rest[0]), rest[1:]
	}
	_ = fs.Parse(rest)

	switch {
	case cmd == "version" || cmd == "--version":
		fmt.Println(versionText())
	case cmd == "job" && len(pos) == 1:
		os.Exit(runJob(rootDir(), pos[0]))
	case cmd == "init-key":
		if err := keychainInit(*svc); err != nil {
			fatal(err.Error())
		}
		fmt.Println(tr("OK: kunci enkripsi dibuat di Keychain (service", "OK: encryption key created in the Keychain (service"), *svc+")")
	case cmd == "serve":
		if !strings.HasPrefix(*addr, "127.0.0.1:") && !strings.HasPrefix(*addr, "[::1]:") {
			fatal(tr("addr harus loopback (127.0.0.1 atau [::1])", "addr must be loopback (127.0.0.1 or [::1])"))
		}
		key, err := readKey(*svc)
		if err != nil {
			fatal(err.Error())
		}
		st := openDB(*dbPath)
		st.MarkStaleJobs(time.Now())
		app := server.NewApp(st, key, core.Config{Origins: splitOrigins(*origin, core.ReadTLD(rootDir()))})
		app.UIDir = *uiDir
		overview.SetLocalSuffixes(core.ActiveTLDs(app.Root))
		system.SetCollector(app, system.NewCollector(app))
		go system.ActiveCollector(app).Run(context.Background())
		go hardware.Run(context.Background(), app)
		go netmon.Run(context.Background(), app)
		go exposure.Run(context.Background(), app)
		go tasks.RunWatch(context.Background(), app)
		go traffic.Run(context.Background(), app)
		go updates.RunHistory(context.Background(), app)
		go updates.RunNews(context.Background(), app)
		go deploy.RunRepos(context.Background(), app)
		go updates.RunCare(context.Background(), app)
		go overview.RunNotify(context.Background(), app)
		go overview.RunPublic(context.Background(), app)
		go overview.RunIsolate(context.Background(), app)
		go overview.RunAlertsWarmer(context.Background(), app)
		go overview.RunUptime(context.Background(), app)
		go menubar.Run(context.Background(), app)
		srv := &http.Server{Addr: *addr, Handler: server.Handler(app), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second, WriteTimeout: 150 * time.Second, IdleTimeout: 60 * time.Second, MaxHeaderBytes: 16 << 10}
		if *hookAddr != "" {
			if !strings.HasPrefix(*hookAddr, "127.0.0.1:") && !strings.HasPrefix(*hookAddr, "[::1]:") {
				fatal(tr("hook-addr harus loopback", "hook-addr must be loopback"))
			}
			hs := &http.Server{Addr: *hookAddr, Handler: deploy.HookHandler(app), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 10 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 16 << 10}
			go func() { fatal(hs.ListenAndServe().Error()) }()
			fmt.Println(tr("penerima webhook di", "webhook receiver on"), *hookAddr)
		}
		fmt.Println(versionText())
		fmt.Println(tr("panel mendengarkan di", "panel listening on"), *addr)
		fatal(srv.ListenAndServe().Error())
	case cmd == "user" && sub == "list":
		st := openDB(*dbPath)
		for _, u := range st.UserRows() {
			fmt.Printf("%-20s %s\n", u.Name, roleTitle(st, u.Role))
		}
	case cmd == "user" && sub == "role":
		if len(pos) != 2 || !accounts.NameRE.MatchString(pos[0]) {
			fatal(tr("pakai: panel user role <nama> admin|viewer", "usage: panel user role <name> admin|viewer"))
		}
		st := openDB(*dbPath)
		if pos[1] != "admin" {
			keepAnAdmin(st, pos[0])
		}
		if !st.SetRole(pos[0], pos[1]) { // the other roles come with sites and databases, which are chosen in the panel
			fatal(tr("user tidak ada atau peran tidak valid (admin|viewer)", "no such user, or the role is not valid (admin|viewer)"))
		}
		// As on the Users page: a token keeps the scope that it was made with, which can be more than it could do under the old role.
		if err := st.RevokeUserTokens(mustUser(st, pos[0]).ID); err != nil {
			fatal(tr("perannya sudah diganti, tetapi token API-nya gagal dicabut. Cabut dengan: panel token list, lalu panel token revoke <id>: ", "the role was changed, but its API tokens could not be revoked. Revoke them with: panel token list, then panel token revoke <id>: ") + err.Error())
		}
		st.Audit("cli", "user_role", pos[0]+" -> "+pos[1]+" (sesi dan token dicabut)", "local", time.Now())
		fmt.Printf(tr("Peran %s sekarang %s (sesi aktif dan token API-nya dicabut)\n", "%s now has the role %s (its active sessions and API tokens were revoked)\n"), pos[0], pos[1])
	case cmd == "user" && sub == "rename":
		if len(pos) != 2 || !accounts.NameRE.MatchString(pos[0]) || !accounts.NameRE.MatchString(pos[1]) {
			fatal(tr("pakai: panel user rename <nama-lama> <nama-baru>", "usage: panel user rename <old-name> <new-name>") + "\n" + nameRule())
		}
		st := openDB(*dbPath)
		if !st.RenameUser(pos[0], pos[1]) {
			fatal(tr("gagal: user lama tidak ada atau nama baru sudah dipakai", "failed: the old user does not exist or the new name is taken"))
		}
		st.Audit("cli", "user_rename", pos[0]+" -> "+pos[1], "local", time.Now())
		fmt.Printf(tr("User %s sekarang %s (sesi aktifnya dicabut; kata sandi, 2FA, dan perangkat tepercaya tetap)\n", "User %s is now %s (its active sessions were revoked; password, 2FA and trusted devices stay)\n"), pos[0], pos[1])
	case cmd == "user" && sub == "remove":
		if len(pos) != 1 || !accounts.NameRE.MatchString(pos[0]) {
			fatal(tr("pakai: panel user remove <nama>", "usage: panel user remove <name>"))
		}
		st := openDB(*dbPath)
		keepAnAdmin(st, pos[0])
		if !st.DeleteUser(pos[0]) {
			fatal(noUser())
		}
		st.Audit("cli", "user_remove", pos[0], "local", time.Now())
		fmt.Println(tr("User dihapus:", "User removed:"), pos[0], tr("(sesi dan recovery code ikut terhapus)", "(its sessions and recovery codes too)"))
	case cmd == "user" && sub == "add":
		if len(pos) != 1 || !accounts.NameRE.MatchString(pos[0]) {
			fatal(nameRule() + tr(". Pakai: panel user add <nama>", ". Usage: panel user add <name>"))
		}
		name := pos[0]
		key, err := readKey(*svc)
		if err != nil {
			fatal(err.Error())
		}
		if *role != "admin" && *role != "viewer" {
			fatal(tr("peran harus admin atau viewer", "the role must be admin or viewer"))
		}
		st := openDB(*dbPath)
		if st.GetUser(name) != nil { // before asking for a password, not after
			fatal(tr("nama sudah dipakai: ", "that name is already taken: ") + name)
		}
		pw := newPassword(*stdin, name)
		k := new2FA(key)
		if err := st.CreateUser(name, crypto.HashPassword(pw), k.sealed, k.hashes); err != nil {
			fatal(tr("gagal membuat user: ", "could not create the user: ") + err.Error())
		}
		if *role != "admin" && !st.SetRole(name, *role) {
			fatal(tr("peran harus admin atau viewer", "the role must be admin or viewer"))
		}
		st.Audit("cli", "user_add", name+" ("+*role+")", "local", time.Now())
		fmt.Println(tr("User dibuat:", "User created:"), name) // .github/e2e/crud.py reads the Indonesian line
		k.print(name)
	case cmd == "audit" && sub == "verify":
		n, err := openDB(*dbPath).VerifyAudit()
		if err != nil {
			fatal(fmt.Sprintf(tr("%v (baris valid sebelumnya: %d)", "%v (valid rows before it: %d)"), err, n))
		}
		fmt.Printf(tr("OK: rantai audit utuh (%d baris)\n", "OK: the audit chain is intact (%d rows)\n"), n)
	case cmd == "token" || cmd == "settings" || (cmd == "user" && (sub == "passwd" || sub == "2fa" || sub == "disable" || sub == "enable" || sub == "reset")):
		if !cliAdmin(openDB(*dbPath), cmd, sub, pos, cliOpts{pwStdin: *stdin, svc: *svc, tname: *tname, scope: *scope, days: *days}) {
			fatal(tr("perintah tidak dikenal", "unknown command"))
		}
	case cmd == "check-conf":
		// Used by `macpanel restore apply`: the site configuration from a backup is subject to the same rules as the configuration editor of the panel.
		if len(pos) != 1 || !core.SiteRE.MatchString(pos[0]) {
			fatal(tr("pakai: panel check-conf <nama situs> < berkas.conf", "usage: panel check-conf <site name> < file.conf"))
		}
		src, err := io.ReadAll(io.LimitReader(os.Stdin, 64<<10))
		if err != nil {
			fatal(err.Error())
		}
		if err := sites.CheckConf(server.NewApp(nil, nil, core.Config{}), pos[0], string(src)); err != nil {
			fatal(err.Error())
		}
		fmt.Println("OK")
	default:
		fatal(tr("perintah tidak dikenal", "unknown command"))
	}
}

func userHome() string {
	h, _ := os.UserHomeDir()
	return h
}

func rootDir() string {
	if r := os.Getenv("MACPANEL_HOME"); r != "" {
		return r
	}
	return filepath.Join(userHome(), "MacPanel")
}

// splitOrigins: the list of origins, separated by commas (during a domain migration both the new and the old name are valid). Empty = panel.<suffix>.
func splitOrigins(raw, tld string) []string {
	var out []string
	for _, o := range strings.Split(raw, ",") {
		if o = strings.TrimSpace(o); o != "" {
			out = append(out, o)
		}
	}
	if len(out) == 0 {
		out = []string{"https://panel." + tld}
	}
	return out
}
