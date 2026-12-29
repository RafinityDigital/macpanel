package menubar

import (
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The card on the Apps page and the one-time offer. Installing and removing go through /api/apps/menubar/..., like the other optional apps.

const (
	bundleID  = "com.macminiops.menubar"
	appAgent  = "MacPanel-menubar" // the User-Agent of the app; `macpanel status` reads the same socket and must not count as the app
	offerKey  = "menubar_offer_hidden"
	aliveFor  = 3 * time.Minute // the app asks every minute
	maxPlist  = 64 << 10
	offerFile = ".config/macminiops/menubar-offered" // written by lab: installed, removed or declined once, so there is nothing left to offer
	appFolder = "Applications/MacPanel.app"
	appPlist  = appFolder + "/Contents/Info.plist"
)

type lastSeen struct {
	mu sync.Mutex
	at time.Time
}

func sawApp(a *core.App) {
	l := core.Local[lastSeen](a, "menubar-seen")
	l.mu.Lock()
	l.at = a.Now()
	l.mu.Unlock()
}

func alive(a *core.App) bool {
	l := core.Local[lastSeen](a, "menubar-seen")
	l.mu.Lock()
	defer l.mu.Unlock()
	return !l.at.IsZero() && a.Now().Sub(l.at) < aliveFor
}

var plistKeyRE = regexp.MustCompile(`<key>(CFBundleIdentifier|MacPanelVersion)</key>\s*<string>([^<]{1,80})</string>`)

// Status: State is none, foreign (another program has that name), off (installed, but it does not ask for anything) or on.
type Status struct {
	State   string `json:"state"`
	Version string `json:"version"`
	Here    bool   `json:"here"`  // the browser runs on the Mac itself, so the icon is on the screen in front of the user
	Offer   bool   `json:"offer"` // show the offer on the Overview
}

func installed(home string) (state, ver string) {
	if at, err := os.Lstat(filepath.Join(home, appFolder)); err != nil {
		return "none", ""
	} else if !at.IsDir() { // a link too: the same rule as owner in cli/labcli/menubar.py
		return "foreign", ""
	}
	fi, err := os.Stat(filepath.Join(home, appPlist))
	if err != nil || fi.Size() > maxPlist {
		return "foreign", ""
	}
	b, _ := os.ReadFile(filepath.Join(home, appPlist))
	got := map[string]string{}
	for _, m := range plistKeyRE.FindAllStringSubmatch(string(b), -1) {
		got[m[1]] = m[2]
	}
	if got["CFBundleIdentifier"] != bundleID {
		return "foreign", ""
	}
	return "off", got["MacPanelVersion"]
}

// Get: GET /api/menubar.
func Get(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	s := Status{Here: onThisMac(a.ClientIP(r))}
	s.State, s.Version = installed(a.Home)
	if s.State == "off" && alive(a) {
		s.State = "on"
	}
	_, err := os.Stat(filepath.Join(a.Home, offerFile))
	s.Offer = s.State == "none" && err != nil && a.Store.Setting(offerKey, "") != "1"
	core.WriteJSON(w, 200, s)
}

// CloseOffer: POST /api/menubar/offer. It does not come back, for any account: the offer is about this Mac, not about a person.
func CloseOffer(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.AdminOnly(w, ss) || !core.DecodeJSON(w, r, &in) {
		return
	}
	if err := a.Store.SetSetting(offerKey, "1"); err != nil {
		core.WriteError(w, 500, "gagal menyimpan pengaturan")
		return
	}
	a.Store.Audit(ss.User, "menubar_offer", "tutup", a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"ok": true})
}

// onThisMac: the address of the browser is one of this Mac (loopback, or its own network or Tailscale address).
func onThisMac(addr string) bool {
	ip := net.ParseIP(addr)
	if ip == nil {
		return false
	}
	if ip.IsLoopback() {
		return true
	}
	own, _ := net.InterfaceAddrs()
	for _, x := range own {
		if n, ok := x.(*net.IPNet); ok && n.IP.Equal(ip) {
			return true
		}
	}
	return false
}
