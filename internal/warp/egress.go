package warp

import (
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/store"
)

// Sumber proxy keluar (WARP, Tor, VPS lewat SSH, proxy kustom). Semua tindakan lewat `lab egress` (tanpa sudo, tanpa shell dari string).
// Pola validasi sengaja sama dengan cli/labcli/proxysrc.py; keduanya memeriksa (dua lapis).
var (
	SourceIDRE = regexp.MustCompile(`^[a-z][a-z0-9-]{1,19}$`)
	hostRE     = regexp.MustCompile(`^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}$`)
	userRE     = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_.-]{0,31}$`)
	fpRE       = regexp.MustCompile(`^SHA256:[A-Za-z0-9+/]{43}$`)
	credRE     = regexp.MustCompile(`^[\x21-\x7e]{1,128}$`)
	keyPathRE  = regexp.MustCompile(`^/[A-Za-z0-9._/@+-]{1,200}$`)
)

// EgressKinds dijaga tes agar sama dengan pilihan `lab egress add`.
var EgressKinds = []string{"tor", "ssh", "custom"}

// EgressActions adalah aksi per sumber yang boleh dikirim ke lab.
var egressActions = map[string]bool{"start": true, "stop": true, "remove": true, "use": true, "test": true}

func validPort(p int) bool { return p >= 1 && p <= 65535 }

func EgressStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"egress", "status"}, 60*time.Second, "gagal membaca sumber proxy")
}

type addIn struct {
	ID          string `json:"id"`
	Kind        string `json:"kind"`
	Host        string `json:"host"`
	User        string `json:"user"`
	SSHPort     int    `json:"ssh_port"`
	Key         string `json:"key"`
	Fingerprint string `json:"fingerprint"`
	Scheme      string `json:"scheme"`
	UpPort      int    `json:"up_port"`
	Password    string `json:"password"`
}

// buildAddArgs memvalidasi masukan dan menyusun argumen `lab egress add`. Mengembalikan pesan galat bila tidak sah.
func buildAddArgs(in addIn) ([]string, string) {
	if in.ID != "" && !SourceIDRE.MatchString(in.ID) {
		return nil, "id sumber tidak valid"
	}
	args := []string{"egress", "add", in.Kind}
	if in.ID != "" {
		args = append(args, "--id", in.ID)
	}
	switch in.Kind {
	case "tor":
	case "ssh":
		if !hostRE.MatchString(in.Host) || !userRE.MatchString(in.User) || !fpRE.MatchString(in.Fingerprint) || !keyPathRE.MatchString(in.Key) || strings.Contains(in.Key, "..") {
			return nil, "host, pengguna, sidik jari (SHA256:...), atau jalur kunci tidak valid"
		}
		port := in.SSHPort
		if port == 0 {
			port = 22
		}
		if !validPort(port) {
			return nil, "port SSH tidak valid"
		}
		args = append(args, "--host", in.Host, "--user", in.User, "--ssh-port", strconv.Itoa(port), "--key", in.Key, "--fingerprint", in.Fingerprint)
	case "custom":
		if (in.Scheme != "http" && in.Scheme != "https" && in.Scheme != "socks5") || !hostRE.MatchString(in.Host) || !validPort(in.UpPort) {
			return nil, "skema, host, atau port proxy tidak valid"
		}
		args = append(args, "--scheme", in.Scheme, "--host", in.Host, "--up-port", strconv.Itoa(in.UpPort))
		if in.User != "" {
			if !credRE.MatchString(in.User) || !credRE.MatchString(in.Password) {
				return nil, "login proxy tidak valid (tanpa spasi atau karakter kendali, maks 128)"
			}
			args = append(args, "--user", in.User)
		} else if in.Password != "" {
			return nil, "password diberikan tanpa user"
		}
	default:
		return nil, "jenis sumber harus tor, ssh, atau custom"
	}
	return args, ""
}

// EgressAdd mendaftarkan sumber. Password proxy kustom dikirim lewat stdin, tidak pernah lewat argumen, dan disamarkan dari jawaban.
func EgressAdd(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in addIn
	if !core.DecodeJSON(w, r, &in) {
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
	a.Mu.Lock()
	res := a.RunLabTimeout(args, stdin, 90*time.Second)
	a.Mu.Unlock()
	if in.Password != "" {
		res.Out = strings.ReplaceAll(res.Out, in.Password, "[disembunyikan]")
	}
	in.Password = ""
	a.Record(w, ss, a.ClientIP(r), "egress_add", in.Kind+" "+in.ID, res)
}

// EgressAction menjalankan start|stop|remove|use|test untuk satu sumber (WARP hanya untuk use dan test).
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
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"egress", act, id}, "", 90*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_"+act, id, res)
}

// EgressInstallTool memasang paket pendukung (tor atau gost) lewat Homebrew, tanpa sudo.
func EgressInstallTool(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Kind string `json:"kind"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Kind != "tor" && in.Kind != "custom" {
		core.WriteError(w, 400, "hanya tor dan custom yang butuh paket tambahan")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"egress", "install-tool", in.Kind}, "", 900*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_install_tool", in.Kind, res)
}
