package main

import (
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/accounts"
	"github.com/RafinityDigital/macpanel/internal/auth"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/settings"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type cliOpts struct {
	pwStdin bool
	svc     string
	tname   string
	scope   string
	days    int
}

// cliAdmin: local commands on the Mac (no network). Returns false if the command is not one of its own.
//
//	panel user passwd <name> [--password-stdin]
//	panel user 2fa on|off <name>
//	panel token create <user> --name N --scope read|operate|full [--days 90]
//	panel token list | revoke <id>
//	panel settings get | set name|theme|session-idle <value>
func cliAdmin(st *store.Store, cmd, sub string, pos []string, o cliOpts) bool {
	switch {
	case cmd == "user" && sub == "passwd":
		if len(pos) != 1 || !accounts.NameRE.MatchString(pos[0]) {
			fatal(tr("pakai: panel user passwd <nama> [--password-stdin]", "usage: panel user passwd <name> [--password-stdin]"))
		}
		u := mustUser(st, pos[0])
		pw := newPassword(o.pwStdin, pos[0])
		if err := st.SetPassword(u.ID, crypto.HashPassword(pw), ""); err != nil {
			fatal(err.Error())
		}
		st.Audit("cli", "user_passwd", pos[0]+" (semua sesi dan perangkat tepercaya dicabut)", "local", time.Now())
		fmt.Printf(tr("Kata sandi %s diganti; semua sesi dan perangkat tepercaya dicabut.\n", "The password of %s was changed; all its sessions and trusted devices were revoked.\n"), pos[0])
	case cmd == "user" && (sub == "disable" || sub == "enable"):
		if len(pos) != 1 || !accounts.NameRE.MatchString(pos[0]) {
			fatal(tr("pakai: panel user disable|enable <nama>", "usage: panel user disable|enable <name>"))
		}
		if sub == "disable" {
			keepAnAdmin(st, pos[0])
		}
		if !st.SetDisabled(pos[0], sub == "disable") {
			fatal(noUser())
		}
		st.Audit("cli", "account_"+sub, pos[0], "local", time.Now())
		done := tr("diaktifkan", "enabled")
		if sub == "disable" {
			done = tr("dinonaktifkan (sesi dicabut)", "disabled (its sessions were revoked)")
		}
		fmt.Println("OK:", pos[0], done)
	case cmd == "user" && sub == "reset":
		if len(pos) != 1 || !accounts.NameRE.MatchString(pos[0]) {
			fatal(tr("pakai: panel user reset <nama>   (kata sandi sementara; wajib diganti saat masuk)", "usage: panel user reset <name>   (a temporary password; it must be changed at login)"))
		}
		u := mustUser(st, pos[0])
		temp := crypto.RandToken()[:20]
		if err := st.SetTempPassword(u.ID, crypto.HashPassword(temp)); err != nil {
			fatal(err.Error())
		}
		st.Audit("cli", "account_reset", pos[0], "local", time.Now())
		fmt.Printf(tr("Kata sandi sementara untuk %s (tampil sekali; sesi, perangkat tepercaya, dan token dicabut):\n", "Temporary password for %s (shown once; its sessions, trusted devices and tokens were revoked):\n"), pos[0])
		fmt.Println("  ", temp)
	case cmd == "user" && sub == "2fa":
		if len(pos) != 2 || (pos[0] != "on" && pos[0] != "off") || !accounts.NameRE.MatchString(pos[1]) {
			fatal(tr("pakai: panel user 2fa on|off <nama>", "usage: panel user 2fa on|off <name>"))
		}
		u := mustUser(st, pos[1])
		if pos[0] == "off" {
			if err := st.DisableTOTP(u.ID, ""); err != nil {
				fatal(err.Error())
			}
			st.Audit("cli", "2fa_disable", pos[1], "local", time.Now())
			fmt.Printf(tr("2FA dimatikan untuk %s (login hanya kata sandi; semua sesi dan perangkat tepercaya dicabut)\n", "2FA is off for %s (login needs only the password; all sessions and trusted devices were revoked)\n"), pos[1])
			return true
		}
		key, err := readKey(o.svc)
		if err != nil {
			fatal(err.Error())
		}
		k := new2FA(key)
		if err := st.EnableTOTP(u.ID, k.sealed, k.hashes, 0, ""); err != nil {
			fatal(err.Error())
		}
		st.Audit("cli", "2fa_enable", pos[1], "local", time.Now())
		fmt.Printf(tr("2FA dinyalakan untuk %s (semua sesi dan perangkat tepercaya dicabut).\n", "2FA is on for %s (all sessions and trusted devices were revoked).\n"), pos[1])
		k.print(pos[1])
	case cmd == "token" && sub == "create":
		if len(pos) != 1 || !accounts.NameRE.MatchString(pos[0]) {
			fatal(tr("pakai: panel token create <user> --name <nama> --scope read|operate|full [--days 90]", "usage: panel token create <user> --name <name> --scope read|operate|full [--days 90]"))
		}
		u := mustUser(st, pos[0])
		if !auth.TokNameRE.MatchString(o.tname) {
			fatal(tr("--name wajib: 1-40 karakter (huruf, angka, spasi, _ . -)", "--name is required: 1-40 characters (letters, digits, spaces, _ . -)"))
		}
		if _, ok := store.TokenScopes[o.scope]; !ok {
			fatal(tr("--scope wajib: read, operate, atau full", "--scope is required: read, operate or full"))
		}
		role := roleOf(st, u.Name)
		if role != store.RoleAdmin && role != store.RoleViewer {
			fatal(tr("Hanya akun admin dan hanya-baca yang punya token API: untuk peran lain server menolaknya", "Only admin and read-only accounts have API tokens: for other roles the server refuses them"))
		}
		note := ""
		if role == store.RoleViewer && o.scope != "read" {
			o.scope = "read"
			note = tr("Akun ini hanya-baca, jadi tokennya juga: tingkatnya read.\n", "This account is read-only, and so is its token: the scope is read.\n")
		}
		if o.days == 0 {
			o.days = 90
		}
		if o.days < 1 || o.days > 365 {
			fatal("--days 1-365")
		}
		tok, id, ok := st.AddToken(u.ID, o.tname, o.scope, o.days, time.Now())
		if !ok {
			fatal(fmt.Sprintf(tr("gagal (maksimum %d token aktif per akun)", "failed (at most %d active tokens per account)"), store.MaxTokens))
		}
		st.Audit("cli", "token_create", fmt.Sprintf("%s untuk %s (%s, %d hari)", o.tname, pos[0], o.scope, o.days), "local", time.Now())
		fmt.Print(note)
		fmt.Printf(tr("Token #%d (%s, %s, %d hari). HANYA tampil sekali:\n%s\n", "Token #%d (%s, %s, %d days). Shown ONLY once:\n%s\n"), id, o.tname, o.scope, o.days, tok)
	case cmd == "token" && sub == "list":
		for _, t := range st.AllTokens(time.Now()) {
			used := "-"
			if t.LastUsed > 0 {
				used = time.Unix(t.LastUsed, 0).Format("2006-01-02 15:04")
			}
			fmt.Printf(tr("#%-3d %-8s %-8s %-20s sampai %s terakhir %s\n", "#%-3d %-8s %-8s %-20s until %s last used %s\n"), t.ID, t.Prefix, t.Scope, t.Owner+"/"+t.Name, time.Unix(t.Expires, 0).Format("2006-01-02"), used)
		}
	case cmd == "token" && sub == "revoke":
		var id int64
		if len(pos) != 1 {
			fatal(tr("pakai: panel token revoke <id>", "usage: panel token revoke <id>"))
		}
		if _, err := fmt.Sscanf(pos[0], "%d", &id); err != nil || !st.RevokeTokenAny(id) {
			fatal(tr("token tidak ada", "no such token"))
		}
		st.Audit("cli", "token_revoke", pos[0], "local", time.Now())
		fmt.Println(tr("Token dicabut:", "Token revoked:"), id)
	case cmd == "settings" && sub == "get":
		fmt.Println("name =", st.Setting("panel_name", store.DefaultName))
		fmt.Println("theme =", st.Setting("theme", "system"))
		fmt.Println("session-idle =", int(st.IdleTTL().Minutes()))
	case cmd == "settings" && sub == "set":
		if len(pos) < 2 {
			fatal(tr("pakai: panel settings set name|theme|session-idle <nilai>", "usage: panel settings set name|theme|session-idle <value>"))
		}
		v := strings.TrimSpace(strings.Join(pos[1:], " "))
		var err error
		switch pos[0] {
		case "name":
			if !settings.NameRE19.MatchString(v) {
				fatal(tr("nama panel: 1-40 karakter (huruf, angka, spasi, _ . & ' -)", "panel name: 1-40 characters (letters, digits, spaces, _ . & ' -)"))
			}
			err = st.SetSetting("panel_name", v)
		case "theme":
			if !settings.Themes[v] {
				fatal(tr("tema: system, light, atau dark", "theme: system, light or dark"))
			}
			err = st.SetSetting("theme", v)
		case "session-idle":
			n, _ := strconv.Atoi(v)
			old := int(st.IdleTTL().Minutes())
			if err := st.SetIdleTTL(n, time.Now()); errors.Is(err, store.ErrIdleChoice) {
				fatal(tr(err.Error(), "session length: 15, 30, 60, 240 or 720 minutes"))
			} else if err != nil {
				fatal(err.Error())
			}
			st.Audit("cli", "session_idle", fmt.Sprintf("%d -> %d menit", old, n), "local", time.Now())
			fmt.Printf(tr("OK: panel keluar sendiri setelah %d menit tidak disentuh\n", "OK: the panel logs out after %d minutes without activity\n"), n)
			return true
		default:
			fatal(tr("kunci: name, theme, atau session-idle", "keys: name, theme or session-idle"))
		}
		if err != nil {
			fatal(err.Error())
		}
		st.Audit("cli", "settings_change", pos[0]+"="+v, "local", time.Now())
		fmt.Println("OK:", pos[0], "=", v)
	default:
		return false
	}
	return true
}

func noUser() string { return tr("user tidak ada", "no such user") }

func roleOf(st *store.Store, name string) string {
	for _, u := range st.UserRows() {
		if u.Name == name {
			return u.Role.Kind
		}
	}
	return ""
}

// roleTitle: admin, viewer, or the name of the role that an admin made.
func roleTitle(st *store.Store, ref store.RoleRef) string {
	if ref.Kind != store.RoleOperator {
		return ref.Kind
	}
	r := st.RoleOf(ref.ID)
	if r == nil {
		return tr("(perannya tidak ada; akun ini tidak bisa masuk)", "(its role is gone; this account cannot sign in)")
	}
	names := r.Titles()
	name := tr(names[0], names[len(names)-1])
	if !r.On {
		name += tr(" (nonaktif)", " (disabled)")
	}
	return name
}

func mustUser(st *store.Store, name string) *store.User {
	u := st.GetUser(name)
	if u == nil {
		fatal(noUser())
	}
	return u
}
