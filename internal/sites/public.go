package sites

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Public access per site (Cloudflare Quick Tunnel through `macpanel public`; publicdomain.go has the addresses that stay). All core security logic is in lab (a
// loopback listener per site, the deny list, the time limit); the panel side adds the confirmation, the step-up and the Activity record.

var publicURLRE = regexp.MustCompile(`^https://[a-z0-9-]+\.trycloudflare\.com$`)

type publicTunnel struct {
	Site        string `json:"site"`
	Active      bool   `json:"active"`
	URL         string `json:"url"`
	Started     int64  `json:"started"`
	Expires     int64  `json:"expires"`
	SecondsLeft int64  `json:"seconds_left"`
	Forever     bool   `json:"forever"`    // no time limit
	Adjustable  bool   `json:"adjustable"` // the time limit can be changed while it is open
	Kind        string `json:"kind"`       // temp = a random address of Cloudflare, fixed = a name on the domain of the owner
	Host        string `json:"host"`       // that name, for fixed
	Reach       *bool  `json:"reach"`      // whether the name can be found on the internet yet; null = not known
	WaitSince   int64  `json:"wait_since"` // since when Cloudflare is being waited for; 0 = not waiting
}

type publicStatus struct {
	Installed  bool              `json:"installed"`
	TTLDefault int               `json:"ttl_default"`
	TTLMin     int               `json:"ttl_min"`
	TTLMax     int               `json:"ttl_max"`
	Tunnels    []publicTunnel    `json:"tunnels"`
	PlainHTTP  []string          `json:"plain_http"` // sites whose visitors over http are not sent to https, open or not
	Auth       []string          `json:"auth"`       // sites that ask for a password at their public address, open or not
	Urgent     core.Urgent       `json:"urgent"`
	Domain     core.PublicDomain `json:"domain"`
}

func readPublic(a *core.App) (publicStatus, bool) {
	var l core.Lenient[publicStatus]
	if _, ok := a.LabData([]string{"public", "status", "--json"}, 30*time.Second, &l); !ok {
		return l.V, false
	}
	st := l.V
	st.Domain.Clean()
	st.Urgent = st.Urgent.Clean()
	for i := range st.Tunnels { // values from lab are limited once more on the panel side
		t := &st.Tunnels[i]
		if t.Kind != "fixed" {
			t.Kind, t.Host = "temp", ""
		} else if !core.HostLabelRE.MatchString(t.Host) {
			t.Host = ""
		}
		if t.Kind == "temp" && !publicURLRE.MatchString(t.URL) || t.Kind == "fixed" && (t.Host == "" || t.URL != "https://"+t.Host+"."+st.Domain.Domain) {
			t.URL = ""
		}
	}
	return st, true
}

func PublicGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	st, ok := readPublic(a)
	if !ok {
		core.WriteError(w, 502, "gagal membaca status akses publik")
		return
	}
	var mine *publicTunnel
	for i := range st.Tunnels {
		if st.Tunnels[i].Site == name {
			mine = &st.Tunnels[i]
		}
	}
	var reach *bool
	var since int64
	if mine != nil {
		reach, since = mine.Reach, mine.WaitSince
	}
	own := false // the site itself asks for a password, at every address
	if s, err := readSite(a, name); err == nil {
		own = s.authOn()
	}
	core.WriteJSON(w, 200, map[string]any{"reach": reach, "wait_since": since, "urgent": st.Urgent,
		"auth": map[string]any{"on": slices.Contains(st.Auth, name), "users": len(authUsers(a, name)), "site": own}, "https": !slices.Contains(st.PlainHTTP, name), "installed": st.Installed, "ttl_default": st.TTLDefault, "ttl_min": st.TTLMin,
		"ttl_max": st.TTLMax, "tunnel": mine, "active_total": len(st.Tunnels), "waf": wafMode(a, name), "real_data": realCopy(a, name),
		"domain": map[string]any{"domain": st.Domain.Domain, "state": st.Domain.State, "leftover": st.Domain.Leftover}})
}

func PublicOn(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		TTL      int   `json:"ttl_min"`
		Forever  bool  `json:"forever"`
		Ack      bool  `json:"ack"`
		RealData bool  `json:"real_data"` // for a copy with the data of its parent: known, and still wanted
		Isolate  *bool `json:"isolate"`   // false = open it without isolating it first
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !in.Ack {
		core.WriteError(w, 400, "centang konfirmasi: situs ini akan terjangkau dari internet lewat alamat acak, bukan hanya dari Tailscale")
		return
	}
	if !realDataOK(a, w, name, in.RealData) {
		return
	}
	if in.TTL == 0 && !in.Forever {
		in.TTL = 120
	}
	ttl, detail, ok := publicTime(w, name, in.TTL, in.Forever)
	if !ok {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	limit, detail, args := withIsolation(in.Isolate, 70*time.Second, detail, "public", "on", name, "--ttl", ttl)
	res := core.Busy()
	if a.LockQuick() {
		res = a.RunLabTimeout(args, "", limit)
		a.Mu.Unlock()
	}
	a.Record(w, ss, a.ClientIP(r), "public_on", detail, res)
}

// realDataOK: a test copy with the data of its parent gets a public address only from somebody who was told so.
func realDataOK(a *core.App, w http.ResponseWriter, name string, ack bool) bool {
	if parent := realCopy(a, name); parent != "" && !ack {
		core.WriteError(w, 400, "centang konfirmasi: salinan ini berisi data asli "+parent)
		return false
	}
	return true
}

// publicTime: the time limit as an argument for lab ("0" = none) and as text for the Activity page.
func publicTime(w http.ResponseWriter, name string, minutes int, forever bool) (arg, detail string, ok bool) {
	if forever && minutes == 0 {
		return "0", name + " ttl=0", true
	}
	if forever || minutes < 5 || minutes > 1440 {
		core.WriteError(w, 400, "batas waktu 5-1440 menit")
		return "", "", false
	}
	n := strconv.Itoa(minutes)
	return n, name + " ttl=" + n + "m", true
}

// PublicTime: POST /api/sites/{name}/public/time {ttl_min} or {forever}. A new time limit, counted from now; the tunnel and its address stay.
func PublicTime(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		TTL     int  `json:"ttl_min"`
		Forever bool `json:"forever"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	ttl, detail, ok := publicTime(w, name, in.TTL, in.Forever)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "public_time", detail, a.Mutate([]string{"public", "ttl", name, ttl}, ""))
}

// PublicHTTPS: POST /api/sites/{name}/public/https {on}. Whether visitors over http are sent to https at the public address. Turning it off lets passwords travel
// unencrypted, so only that asks for the password again.
func PublicHTTPS(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		On *bool `json:"on"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.On == nil { // left out is not the same as off
		core.WriteError(w, 400, "sebutkan on: true untuk selalu memakai https, false untuk mengizinkan http")
		return
	}
	value := "on"
	if !*in.On {
		value = "off"
		if !a.RequireStepUp(w, ss) {
			return
		}
	}
	a.Record(w, ss, a.ClientIP(r), "public_https_"+value, name, a.Mutate([]string{"public", "https", name, value}, ""))
}

// PublicAuth: POST /api/sites/{name}/public/auth {on}. A password at the public address only; the address in the home network and in Tailscale stays as it is.
func PublicAuth(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		On *bool `json:"on"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.On == nil {
		core.WriteError(w, 400, "sebutkan on: true untuk meminta kata sandi di alamat publik, false untuk tidak")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	value := map[bool]string{true: "on", false: "off"}[*in.On]
	a.Record(w, ss, a.ClientIP(r), "public_auth_"+value, name, a.Mutate([]string{"public", "auth", name, value}, ""))
}

type checkItem struct {
	ID     string `json:"id"`
	Level  string `json:"level"` // bad, warn or ok
	Detail string `json:"detail"`
}

var checkID = regexp.MustCompile(`^[a-z_]{1,20}$`)

// PublicCheck: GET /api/sites/{name}/public/check. What to look at before the site is opened to the internet. It warns and never refuses. What could not be
// looked at is left out by the CLI, so that it does not count as good.
func PublicCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	var d struct{ Items []checkItem }
	if _, ok := a.LabData([]string{"public", "check", name, "--json"}, 30*time.Second, &d); !ok {
		core.WriteError(w, 502, "gagal memeriksa situs ini")
		return
	}
	out := []checkItem{}
	for _, x := range d.Items {
		if checkID.MatchString(x.ID) && slices.Contains([]string{"bad", "warn", "ok"}, x.Level) {
			x.Detail = store.Clean(core.Scrub(x.Detail), 500)
			out = append(out, x)
		}
	}
	core.WriteJSON(w, 200, map[string]any{"items": out})
}

// OpenSite: a site that is open to the internet without a time limit, at a random address or at one that stays. URL is empty while its tunnel is being connected.
type OpenSite struct {
	Name, URL string
	Started   int64 // when the user opened it; a tunnel that starts again keeps this
	Fixed     bool  // an address that stays, on the domain of the owner
	Paused    bool  // its site is paused: the address answers 404 until the site is resumed
}

// OpenForever reads the state files of lab: often enough called to be worth no process of its own.
func OpenForever(a *core.App) []OpenSite {
	files, _ := filepath.Glob(filepath.Join(a.Home, ".config/macminiops/public/*.json"))
	out := []OpenSite{}
	for _, f := range files {
		name := strings.TrimSuffix(filepath.Base(f), ".json")
		b, err := os.ReadFile(f)
		var st struct {
			Kind    string `json:"kind"`
			URL     string `json:"url"`
			Started int64  `json:"started"`
			Expires *int64 `json:"expires"`
			Paused  bool   `json:"paused"`
		}
		if err != nil || !core.SiteRE.MatchString(name) || json.Unmarshal(b, &st) != nil || st.Expires == nil || *st.Expires != 0 {
			continue
		}
		fixed := st.Kind == "fixed"
		if !publicURLRE.MatchString(st.URL) && (!fixed || !fixedURL(st.URL)) {
			st.URL = ""
		}
		out = append(out, OpenSite{Name: name, URL: st.URL, Started: st.Started, Fixed: fixed, Paused: fixed && st.Paused})
	}
	return out
}

func PublicOff(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name := r.PathValue("name")
	if !core.SiteRE.MatchString(name) { // not SiteParam: it must also be possible to close access to a site that is paused or already removed
		core.WriteError(w, 400, "nama situs tidak valid")
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "public_off", name, a.Mutate([]string{"public", "off", name}, ""))
}
