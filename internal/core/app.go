package core

import (
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

type Level int

const (
	Public Level = iota // no session
	Pwd                 // session at the password stage (waiting for TOTP)
	Full                // full session (password + TOTP)
	Any                 // Pwd or Full
)

type Config struct {
	Origins []string // allowed origins, e.g. https://panel.lab
}

type App struct {
	Store       *store.Store
	Key         []byte
	Cfg         Config
	Dummy       string
	Now         func() time.Time
	LabBin      string // lab binary (fixed path)
	Home        string // home folder of the user
	Root        string // MACPANEL_HOME (default ~/MacPanel)
	Wwwroot     string // boundary of the site folders: <root>/wwwroot
	SitesDir    string // folder with the nginx site configuration (the panel only reads it)
	ApacheDir   string // folder with the Apache vhosts (the panel only reads it; written by `macpanel apache`)
	TLD         string
	NginxDir    string // folder config nginx (snippets)
	CertDir     string
	LogDir      string // access logs per site
	ErrLog      string
	Timeout     time.Duration  // time limit of each quick action
	LongTimeout time.Duration  // limit for long actions (install, update)
	BG          sync.WaitGroup // background actions that are still running
	Mu          sync.Mutex     // one mutating action at a time
	UIDir       string         // folder with the built UI (empty = no UI)
	ProbeAddr   string         // loopback:443 for the site checks (empty = no checks)
	MutGen      atomic.Uint64  // goes up whenever a mutating action finishes; read caches use it to know that their data is stale
	ext         sync.Map       // state that belongs to each domain (see local)
}

type Route struct {
	Method, Path string
	Level        Level
	H            func(*App, http.ResponseWriter, *http.Request, *store.Session)
}

const (
	LockWindow    = 15 * time.Minute
	MaxPerUser    = 5  // wrong attempts per account from one IP, per trusted device, per 2FA stage, or per session holder (see attempts.go)
	MaxPerUserAll = 20 // wrong attempts per account from all IPs
	MaxPerIP      = 10
	CookieName    = "__Host-panel"
	MaxBodySize   = 8 << 10
)

// EnvOr reads an optional environment variable (used for demo/test instances); the default is used when it is empty.
func EnvOr(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

// SitesLog: the visits to all sites, one JSON object per line, in the format that `macpanel waf` sets up (cli/labcli/waf.py). The panel's own checks are not in it.
func (a *App) SitesLog() string { return filepath.Join(filepath.Dir(a.LogDir), "macpanel-sites.log") }

// FormsLog: what was found in the forms of public sites, one JSON object per line (internal/inspect). It has the addresses of visitors, never what they sent.
func (a *App) FormsLog() string { return filepath.Join(filepath.Dir(a.LogDir), "macpanel-forms.log") }
