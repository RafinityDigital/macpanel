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

// Sumber proxy keluar (WARP, Tor, VPS lewat SSH, proxy kustom, akun atau langganan lewat mihomo). Semua tindakan lewat `lab egress` (tanpa sudo, tanpa shell dari string).
// Pola validasi sengaja sama dengan cli/labcli/proxysrc.py; keduanya memeriksa (dua lapis).
var (
	SourceIDRE = regexp.MustCompile(`^[a-z][a-z0-9-]{1,19}$`)
	hostRE     = regexp.MustCompile(`^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}$`)
	userRE     = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_.-]{0,31}$`)
	fpRE       = regexp.MustCompile(`^SHA256:[A-Za-z0-9+/]{43}$`)
	credRE     = regexp.MustCompile(`^[\x21-\x7e]{1,128}$`)
	serverRE   = regexp.MustCompile(`^(?:auto|[0-9a-f]{12})$`)
	keyPathRE  = regexp.MustCompile(`^/[A-Za-z0-9._/@+-]{1,200}$`)
)

// EgressKinds dijaga tes agar sama dengan pilihan `lab egress add`.
var EgressKinds = []string{"tor", "ssh", "custom", "proxy"}

// Batas tempelan akun: sama dengan MAX_PASTE di cli/labcli/mihomo.py. Badan JSON boleh lebih besar karena baris baru dan kutip di-escape.
const (
	maxAccounts = 1 << 20
	maxAddBody  = 2<<20 + 16<<10
)

// EgressActions adalah aksi per sumber yang boleh dikirim ke lab.
var egressActions = map[string]bool{"start": true, "stop": true, "remove": true, "use": true, "test": true, "delay": true, "refresh": true}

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
	Accounts    string `json:"accounts"`
	TLS         string `json:"tls"`
	AllowHTTP   bool   `json:"allow_http"`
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
	case "proxy":
		if strings.TrimSpace(in.Accounts) == "" || len(in.Accounts) > maxAccounts {
			return nil, "tempelan akun kosong atau terlalu besar (maks 1 MB)"
		}
		switch in.TLS {
		case "", "ask":
		case "verify", "insecure":
			args = append(args, "--tls", in.TLS)
		default:
			return nil, "pilihan sertifikat tidak valid"
		}
		if in.AllowHTTP {
			args = append(args, "--allow-http")
		}
	default:
		return nil, "jenis sumber harus tor, ssh, custom, atau proxy"
	}
	return args, ""
}

// EgressAdd mendaftarkan sumber. Password proxy kustom dan akun atau URL langganan dikirim lewat stdin, tidak pernah lewat argumen, dan disamarkan dari jawaban.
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

// actionTimeout di bawah WriteTimeout server (150 detik): mengunduh langganan, memeriksa ratusan server, lalu mengujinya bisa lama.
const actionTimeout = 120 * time.Second

// hideLines membuang setiap baris rahasia dari keluaran. Lab memang tidak mencetaknya; ini lapis kedua sebelum disimpan sebagai job.
func hideLines(out, secret string) string {
	for _, ln := range strings.Split(secret, "\n") {
		if ln = strings.TrimSpace(ln); len(ln) >= 8 {
			out = strings.ReplaceAll(out, ln, "[disembunyikan]")
		}
	}
	return out
}

// EgressServers: daftar server satu koneksi (nama, jenis, alamat tersamar, jeda); tanpa rahasia.
func EgressServers(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id := r.PathValue("id")
	if !SourceIDRE.MatchString(id) {
		core.WriteError(w, 400, "sumber atau aksi tidak valid")
		return
	}
	core.LabJSON(a, w, []string{"egress", "servers", id}, 60*time.Second, "gagal membaca daftar server")
}

// EgressPick memilih server lewat kunci dari EgressServers, atau "auto".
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

// EgressAction menjalankan start|stop|remove|use|refresh|test|delay untuk satu sumber (WARP hanya untuk use dan test).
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
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"egress", act, id}, "", actionTimeout)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_"+act, id, res)
}

// EgressInstallTool memasang paket pendukung (tor, gost, atau mihomo) lewat Homebrew, tanpa sudo.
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
	res := a.RunLabTimeout([]string{"egress", "install-tool", in.Kind}, "", 900*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_install_tool", in.Kind, res)
}
