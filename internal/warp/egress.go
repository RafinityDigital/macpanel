package warp

import (
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Outgoing proxy sources (WARP, Tor, custom proxy, account or subscription through mihomo). Every action goes through `macpanel egress` (no sudo, no shell from a
// string). The validation patterns are the same as in cli/labcli/proxysrc.py on purpose; both check (two layers).
var (
	SourceIDRE = regexp.MustCompile(`^[a-z][a-z0-9-]{1,19}$`)
	hostRE     = regexp.MustCompile(`^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}$`)
	credRE     = regexp.MustCompile(`^[\x21-\x7e]{1,128}$`)
	serverRE   = regexp.MustCompile(`^(?:auto|[0-9a-f]{12})$`)
)

// EgressKinds is kept the same as the choices of `macpanel egress add` by a test.
var EgressKinds = []string{"tor", "custom", "proxy"}

// Limit for pasted accounts: same as MAX_PASTE in cli/labcli/mihomo.py. The JSON body may be larger because newlines and quotes are escaped.
const (
	maxAccounts = 1 << 20
	maxAddBody  = 2<<20 + 16<<10
)

// egressActions are the actions per source that may be sent to lab.
var egressActions = map[string]bool{"start": true, "stop": true, "remove": true, "use": true, "test": true, "delay": true, "refresh": true}

func validPort(p int) bool { return p >= 1 && p <= 65535 }

func EgressStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"egress", "status"}, 60*time.Second, "gagal membaca sumber proxy")
}

type addIn struct {
	ID        string `json:"id"`
	Name      string `json:"name"`
	Kind      string `json:"kind"`
	Host      string `json:"host"`
	User      string `json:"user"`
	Scheme    string `json:"scheme"`
	UpPort    int    `json:"up_port"`
	Password  string `json:"password"`
	Accounts  string `json:"accounts"`
	TLS       string `json:"tls"`
	AllowHTTP bool   `json:"allow_http"`
}

// validName: a rough check before it goes into the arguments; the full rules (not a link, not a secret, not in use yet) are in lab.
func validName(s string) bool {
	return utf8.ValidString(s) && utf8.RuneCountInString(s) <= 40 && !strings.ContainsFunc(s, unicode.IsControl)
}

func validScheme(s string) bool { return s == "http" || s == "https" || s == "socks5" }

// tlsArgs: the user's answer about the certificate; empty or "ask" = lab stops and asks.
func tlsArgs(v string) ([]string, bool) {
	switch v {
	case "", "ask":
		return nil, true
	case "verify", "insecure":
		return []string{"--tls", v}, true
	}
	return nil, false
}

// buildAddArgs validates the input and builds the arguments of `macpanel egress add`. Returns an error message when it is invalid.
func buildAddArgs(in addIn) ([]string, string) {
	if in.ID != "" && !SourceIDRE.MatchString(in.ID) {
		return nil, "id sumber tidak valid"
	}
	if !validName(in.Name) {
		return nil, "nama harus 1-40 karakter, satu baris, dan bukan tautan atau password"
	}
	args := []string{"egress", "add", in.Kind}
	if in.ID != "" {
		args = append(args, "--id", in.ID)
	}
	if in.Name != "" || in.Kind == "proxy" { // account without a name: lab takes it from the account or its subscription
		args = append(args, "--name="+in.Name)
	}
	switch in.Kind {
	case "tor":
	case "custom":
		if !validScheme(in.Scheme) || !hostRE.MatchString(in.Host) || !validPort(in.UpPort) {
			return nil, "skema, host, atau port proxy tidak valid"
		}
		args = append(args, "--scheme", in.Scheme, "--host", in.Host, "--up-port", strconv.Itoa(in.UpPort))
		if in.User != "" {
			if !credRE.MatchString(in.User) || !credRE.MatchString(in.Password) {
				return nil, "login proxy tidak valid (tanpa spasi atau karakter kendali, maks 128)"
			}
			user := []string{"--user", in.User}
			if in.User[0] == '-' { // argparse would take it for another option
				user = []string{"--user=" + in.User}
			}
			args = append(args, user...)
		} else if in.Password != "" {
			return nil, "password diberikan tanpa user"
		}
	case "proxy":
		if strings.TrimSpace(in.Accounts) == "" || len(in.Accounts) > maxAccounts {
			return nil, "tempelan akun kosong atau terlalu besar (maks 1 MB)"
		}
		tls, ok := tlsArgs(in.TLS)
		if !ok {
			return nil, "pilihan sertifikat tidak valid"
		}
		args = append(args, tls...)
		if in.AllowHTTP {
			args = append(args, "--allow-http")
		}
	default:
		return nil, "jenis sumber harus tor, custom, atau proxy"
	}
	return args, ""
}

// EgressAdd registers a source. The password of a custom proxy and the account or subscription URL are sent through stdin, never through the arguments, and
// masked in the response.
func EgressAdd(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in addIn
	if !core.DecodeJSONLimit(w, r, &in, maxAddBody) {
		return
	}
	args, msg := buildAddArgs(in)
	if msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	stdin := ""
	if in.Kind == "custom" && in.User != "" {
		stdin = in.Password + "\n"
	}
	if in.Kind == "proxy" {
		stdin = in.Accounts
	}
	a.Mu.Lock()
	res := a.RunLabTimeout(args, stdin, actionTimeout)
	a.Mu.Unlock()
	if in.Password != "" {
		res.Out = strings.ReplaceAll(res.Out, in.Password, "[disembunyikan]")
	}
	if in.Kind == "proxy" {
		res.Out = hideLines(res.Out, in.Accounts)
	}
	in.Password, in.Accounts = "", ""
	a.Record(w, ss, a.ClientIP(r), "egress_add", in.Kind+" "+in.ID, res)
}

// actionTimeout is longer than all steps of lab together: testing hundreds of servers, waiting for the root service, then going back to the old connection on
// failure. A panel that stops first would also kill that rollback. The server's WriteTimeout (150 seconds) is no limit: WriteJSON sets a new deadline.
const actionTimeout = 300 * time.Second

// hideLines removes every secret line from the output. Lab does not print them anyway; this is the second layer before it is stored as a job.
func hideLines(out, secret string) string {
	for _, ln := range strings.Split(secret, "\n") {
		if ln = strings.TrimSpace(ln); len(ln) >= 8 {
			out = strings.ReplaceAll(out, ln, "[disembunyikan]")
		}
	}
	return out
}

// EgressServers: the server list of one connection (name, type, masked address, delay); no secrets.
func EgressServers(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id := r.PathValue("id")
	if !SourceIDRE.MatchString(id) {
		core.WriteError(w, 400, "sumber atau aksi tidak valid")
		return
	}
	core.LabJSON(a, w, []string{"egress", "servers", id}, 60*time.Second, "gagal membaca daftar server")
}

// EgressPick picks a server by its key from EgressServers, or "auto".
func EgressPick(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Server string `json:"server"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	if !SourceIDRE.MatchString(id) || !serverRE.MatchString(in.Server) {
		core.WriteError(w, 400, "sumber atau server tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"egress", "pick", id, in.Server}, "", actionTimeout)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_pick", id, res)
}

type editIn struct {
	Name      *string `json:"name"`
	Accounts  string  `json:"accounts"`
	TLS       string  `json:"tls"`
	AllowHTTP bool    `json:"allow_http"`
	Scheme    string  `json:"scheme"`
	Host      string  `json:"host"`
	UpPort    int     `json:"up_port"`
	User      string  `json:"user"`
	Password  string  `json:"password"`
	NoLogin   bool    `json:"no_login"`
}

// buildEditArgs: an empty field means no change. Returns (arguments, stdin, error message).
func buildEditArgs(id string, in editIn) ([]string, string, string) {
	args, stdin := []string{"egress", "edit", id}, ""
	if in.Name != nil {
		if !validName(*in.Name) {
			return nil, "", "nama harus 1-40 karakter, satu baris, dan bukan tautan atau password"
		}
		args = append(args, "--name="+*in.Name)
	}
	custom := in.Scheme != "" || in.Host != "" || in.UpPort != 0 || in.User != "" || in.NoLogin
	if in.Accounts != "" {
		if custom || strings.TrimSpace(in.Accounts) == "" || len(in.Accounts) > maxAccounts {
			return nil, "", "tempelan akun kosong atau terlalu besar (maks 1 MB)"
		}
		tls, ok := tlsArgs(in.TLS)
		if !ok {
			return nil, "", "pilihan sertifikat tidak valid"
		}
		args = append(append(args, "--config-stdin"), tls...)
		if in.AllowHTTP {
			args = append(args, "--allow-http")
		}
		stdin = in.Accounts
	}
	if custom {
		if !validScheme(in.Scheme) || !hostRE.MatchString(in.Host) || !validPort(in.UpPort) {
			return nil, "", "skema, host, atau port proxy tidak valid"
		}
		args = append(args, "--scheme", in.Scheme, "--host", in.Host, "--up-port", strconv.Itoa(in.UpPort))
		if in.User != "" {
			if in.NoLogin || !credRE.MatchString(in.User) || !credRE.MatchString(in.Password) {
				return nil, "", "login proxy tidak valid (tanpa spasi atau karakter kendali, maks 128)"
			}
			args = append(args, "--user="+in.User)
			stdin = in.Password + "\n"
		} else if in.NoLogin {
			args = append(args, "--no-login")
		}
	}
	if in.Password != "" && in.User == "" {
		return nil, "", "password diberikan tanpa user"
	}
	if len(args) == 3 {
		return nil, "", "tidak ada perubahan yang dikirim"
	}
	return args, stdin, ""
}

// EgressEdit changes the name or content of a connection. Secrets only go through stdin and are never sent back; lab tests new content before swapping it in.
func EgressEdit(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in editIn
	if !core.DecodeJSONLimit(w, r, &in, maxAddBody) {
		return
	}
	id := r.PathValue("id")
	if !SourceIDRE.MatchString(id) {
		core.WriteError(w, 400, "sumber atau aksi tidak valid")
		return
	}
	args, stdin, msg := buildEditArgs(id, in)
	if msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout(args, stdin, actionTimeout)
	a.Mu.Unlock()
	res.Out = hideLines(res.Out, stdin)
	if in.Password != "" {
		res.Out = strings.ReplaceAll(res.Out, in.Password, "[disembunyikan]")
	}
	a.Record(w, ss, a.ClientIP(r), "egress_edit", id, res)
}

// EgressServerEdit adds, renames or removes one server inside an account connection.
func EgressServerEdit(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Op       string `json:"op"`
		Server   string `json:"server"`
		Name     string `json:"name"`
		Accounts string `json:"accounts"`
		TLS      string `json:"tls"`
	}
	if !core.DecodeJSONLimit(w, r, &in, maxAddBody) {
		return
	}
	id := r.PathValue("id")
	known := in.Op == "add" || (in.Server != "auto" && serverRE.MatchString(in.Server) && (in.Op == "rename" || in.Op == "remove"))
	if !SourceIDRE.MatchString(id) || !known {
		core.WriteError(w, 400, "sumber atau server tidak valid")
		return
	}
	args, stdin := []string{"egress", "server", in.Op, id}, ""
	switch in.Op {
	case "add":
		if strings.TrimSpace(in.Accounts) == "" || len(in.Accounts) > maxAccounts {
			core.WriteError(w, 400, "tempelan akun kosong atau terlalu besar (maks 1 MB)")
			return
		}
		tls, ok := tlsArgs(in.TLS)
		if !ok {
			core.WriteError(w, 400, "pilihan sertifikat tidak valid")
			return
		}
		args, stdin = append(args, tls...), in.Accounts
	case "rename":
		if !validName(in.Name) {
			core.WriteError(w, 400, "nama harus 1-40 karakter, satu baris, dan bukan tautan atau password")
			return
		}
		args = append(args, "--", in.Server, in.Name) // "--": a name may start with a minus sign
	default:
		args = append(args, in.Server)
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout(args, stdin, actionTimeout)
	a.Mu.Unlock()
	res.Out = hideLines(res.Out, stdin)
	a.Record(w, ss, a.ClientIP(r), "egress_server_"+in.Op, id, res)
}

// EgressAction runs start|stop|remove|use|refresh|test|delay for one source (WARP only for use and test).
func EgressAction(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, act := r.PathValue("id"), r.PathValue("action")
	if !egressActions[act] || !(SourceIDRE.MatchString(id) || id == "warp") {
		core.WriteError(w, 400, "sumber atau aksi tidak valid")
		return
	}
	if id == "warp" && act != "use" && act != "test" {
		core.WriteError(w, 400, "WARP diatur lewat rinciannya di kartu Koneksi")
		return
	}
	if act == "test" {
		core.LabJSON(a, w, []string{"egress", "test", id}, 90*time.Second, "uji sumber proxy gagal")
		return
	}
	if act == "delay" {
		core.LabJSON(a, w, []string{"egress", "delay", id}, 90*time.Second, "gagal menguji jeda server")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	var unlock func()
	if act == "use" || act == "stop" || act == "remove" { // depends on whether the system proxy is on, so it takes turns with the off button
		unlock = lockBoth(a, netMu(a))
	} else {
		a.Mu.Lock()
		unlock = a.Mu.Unlock
	}
	res := a.RunLabTimeout([]string{"egress", act, id}, "", actionTimeout)
	unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_"+act, id, res)
}

// EgressInstallTool installs a supporting package (tor, gost or mihomo) through Homebrew, without sudo.
func EgressInstallTool(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Kind string `json:"kind"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Kind != "tor" && in.Kind != "custom" && in.Kind != "proxy" {
		core.WriteError(w, 400, "hanya tor, custom, dan proxy yang butuh paket tambahan")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"egress", "install-tool", in.Kind}, "", 960*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_install_tool", in.Kind, res)
}
