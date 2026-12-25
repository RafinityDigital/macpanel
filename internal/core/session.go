package core

import (
	"crypto/subtle"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// tokenAllowed: rute yang tidak pernah boleh dipanggil dengan token.
func TokenAllowed(method, path string) bool {
	switch {
	case strings.HasPrefix(path, "/api/auth/"), strings.HasPrefix(path, "/api/me/"), strings.HasPrefix(path, "/api/security/"):
		return false
	case strings.HasSuffix(path, "/creds"), strings.HasSuffix(path, "/env"):
		return false
	case strings.HasPrefix(path, "/api/accounts"), strings.HasPrefix(path, "/api/dbroot"), strings.HasPrefix(path, "/api/notify"):
		return false
	case method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/hw/"), method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/exposure/"), method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/clean/"):
		return false
	case method != "GET" && method != "HEAD" && strings.Contains(path, "/dbusers"):
		return false
	case method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/restore/"): // menerima kunci privat dan menjalankan kode proyek
		return false
	case method != "GET" && method != "HEAD" && adminHands(path):
		return false
	}
	return true
}

// adminHands: rute pengubah yang handlernya hanya melayani admin di browser (AdminOnly atau HumanOnly): riwayat, jejak audit, dan disk.
// Disebut di sini supaya tidak diiklankan ke token yang pasti ditolak.
func adminHands(path string) bool {
	for _, p := range []string{"/api/jobs/", "/api/alerts/", "/api/history/", "/api/audit/", "/api/docker/location/"} {
		if strings.HasPrefix(path, p) {
			return true
		}
	}
	return path == "/api/sys/drive" || path == "/api/sys/vol/scan"
}

// operateRoutes: rute pengubah yang jalan dengan token "operate" karena handlernya tidak meminta kata sandi ulang. Isinya nama aksi bila hanya
// sebagian aksi di rute itu yang tidak memintanya. Dicocokkan dengan handler oleh TestTokenScopeMatchesTheHandlers.
var operateRoutes = map[string][]string{
	"/api/sites": nil, "/api/sites/new": nil, "/api/sites/{name}/settings": nil, "/api/sites/{name}/public/off": nil, "/api/sites/{name}/{action}": {"enable"},
	"/api/deploy/key": nil, "/api/deploy/host/check": nil,
	"/api/db": nil, "/api/db/{engine}/{name}/dump": nil, "/api/settings": nil,
	"/api/php/default": nil, "/api/php/{version}/install": nil, "/api/runtime/{tool}/{version}/install": nil, "/api/runtime/{tool}/{version}/use": nil,
	"/api/tasks/{kind}/{name}/restart": nil, "/api/services/{id}/{action}": {"start"},
	"/api/docker/power": {"start"}, "/api/docker/containers/{id}/{action}": {"start", "stop", "restart"},
	"/api/packages/remove/preview": nil, "/api/packages/autoremove/preview": nil, "/api/sys/disk/recount": nil,
	"/api/domain/check": nil, "/api/doh/test": nil, "/api/firewall/confirm": nil, "/api/setup/card": nil,
	"/api/warp/connect": nil, "/api/warp/disconnect": nil, "/api/warp/ip": nil, "/api/tun/{action}": {"off"}, "/api/egress/{id}/{action}": {"test", "delay"},
}

// readRoutes: reader routes where part of the content needs a "full" token. Listed is the part a "read" token may have (the kind value for site logs).
var readRoutes = map[string][]string{"/api/sites/{name}/logs": {"access", "error"}}

// TokenScope: tingkat token terendah untuk pola rute ini ("" = tertutup untuk token), dan nama aksinya bila tingkat itu hanya cukup untuk
// sebagian aksi (sisanya butuh "full").
func TokenScope(method, path string) (string, []string) {
	switch {
	case !TokenAllowed(method, path):
		return "", nil
	case method == "GET" || method == "HEAD":
		return "read", readRoutes[path]
	}
	if only, ok := operateRoutes[path]; ok {
		return "operate", only
	}
	return "full", nil
}

// bearer membaca "Authorization: Bearer <token>". Kembalian nil + kode bila tidak sah.
func (a *App) bearer(r *http.Request) (*store.Session, int) {
	ip, now := a.ClientIP(r), a.Now()
	ss := a.Store.TokenSession(strings.TrimSpace(strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")), ip, now)
	if ss != nil {
		return ss, 0 // token sah tidak ikut terkunci oleh skrip lain di komputer yang sama; token acak 256 bit tidak bisa ditebak
	}
	// Terpisah dari hitungan login, supaya token kedaluwarsa tidak mengunci form masuk. Di atas batas tidak ada lagi yang ditulis ke audit.
	if _, ok := a.Store.TakeAttempts([]store.Limit{{Key: "tok:" + ip, Max: MaxPerIP * 3}}, now.Add(-LockWindow), now); !ok {
		return nil, 429
	}
	a.Store.Audit("token", "token_fail", "", ip, now)
	return nil, 401
}

func HumanOnly(w http.ResponseWriter, ss *store.Session) bool {
	if ss.Via == "token" {
		WriteError(w, 403, "tidak tersedia lewat token API")
		return false
	}
	return true
}

func (a *App) Session(r *http.Request) *store.Session {
	c, err := r.Cookie(CookieName)
	if err != nil {
		return nil
	}
	return a.Store.GetSession(c.Value, a.Now(), idleOf(r))
}

// idleOf membaca X-Idle: detik sejak masukan terakhir di halaman, dikirim UI pada tiap permintaan. UI menyegarkan datanya sendiri tiap beberapa detik;
// tanpa keterangan ini tab yang ditinggal terbuka tampak dipakai terus dan batasnya (Store.IdleTTL) tidak pernah berlaku.
func idleOf(r *http.Request) time.Duration {
	n, err := strconv.Atoi(r.Header.Get("X-Idle"))
	if err != nil || n < 0 {
		return 0
	}
	return time.Duration(min(n, 86400)) * time.Second
}

// sessionHeaders memberi tahu UI kapan sesi ini berakhir, di tiap jawaban: X-Idle-Limit = batas tanpa sentuhan yang berlaku sekarang (detik), dan
// X-Session-Left = sisa sampai batas mutlak. UI memakainya untuk memberi peringatan sebelum keluar; batas yang baru diubah admin ikut terbaca di
// semua tab dan perangkat tanpa memuat ulang halaman.
func sessionHeaders(w http.ResponseWriter, ss *store.Session, now time.Time) {
	w.Header().Set("X-Idle-Limit", strconv.Itoa(int(ss.Idle.Seconds())))
	w.Header().Set("X-Session-Left", strconv.FormatInt(ss.Expires-now.Unix(), 10))
}

func (a *App) Wrap(rt Route) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		SecHeaders(w)
		var ss *store.Session
		if rt.Level != Public {
			ss = a.Session(r)
			if ss == nil && rt.Level == Full && strings.HasPrefix(r.Header.Get("Authorization"), "Bearer ") {
				var code int
				if ss, code = a.bearer(r); ss == nil {
					WriteError(w, code, map[int]string{401: "token tidak valid", 429: "terlalu banyak percobaan"}[code])
					return
				}
			}
			if ss == nil || (rt.Level == Pwd && ss.Stage != "pwd") || (rt.Level == Full && ss.Stage != "full") {
				WriteError(w, 401, "unauthenticated")
				return
			}
		}
		if ss != nil && ss.Via != "token" && ss.Stage == "full" {
			sessionHeaders(w, ss, a.Now())
		}
		if ss != nil && ss.MustChange && ss.Via != "token" && ss.Stage == "full" && !mustChangeOK(r.URL.Path) {
			WriteError(w, 403, "ganti kata sandi sementara dulu")
			return
		}
		if ss != nil && ss.Via == "token" {
			if !TokenAllowed(r.Method, r.URL.Path) {
				WriteError(w, 403, "tidak tersedia lewat token API")
				return
			}
			if r.Method != "GET" && r.Method != "HEAD" {
				if ss.Scope == "read" {
					WriteError(w, 403, "token baca-saja")
					return
				}
				if ss.Role == "viewer" {
					WriteError(w, 403, "akun ini hanya-baca")
					return
				}
				a.Store.Audit(ss.User, "api_call", ss.TokenName+" "+r.Method+" "+r.URL.Path, a.ClientIP(r), a.Now())
			}
			rt.H(a, w, r, ss)
			return
		}
		if r.Method != "GET" && r.Method != "HEAD" {
			if ss != nil && ss.Stage == "full" && ss.Role == "viewer" && !viewerSelfService(r.URL.Path) {
				WriteError(w, 403, "akun ini hanya-baca")
				return
			}
			if !a.originOK(r) {
				WriteError(w, 403, "forbidden")
				return
			}
			if ss != nil && subtle.ConstantTimeCompare([]byte(r.Header.Get("X-CSRF-Token")), []byte(ss.CSRF)) != 1 {
				WriteError(w, 403, "forbidden")
				return
			}
		}
		rt.H(a, w, r, ss)
	}
}

// RequireStepUp dipakai aksi destruktif (fase berikutnya).
func (a *App) RequireStepUp(w http.ResponseWriter, ss *store.Session) bool {
	if ss.Via == "token" {
		if ss.Scope == "full" {
			return true
		}
		WriteError(w, 403, "aksi ini butuh token tingkat 'full'")
		return false
	}
	if ss.StepUp > a.Now().Unix() {
		return true
	}
	WriteError(w, 403, "butuh verifikasi kata sandi ulang")
	return false
}

// mustChangeOK: akun dengan kata sandi sementara hanya boleh mengganti kata sandi, menyiapkan 2FA, dan memilih bahasanya.
func mustChangeOK(p string) bool {
	return p == "/api/me" || p == "/api/me/password" || p == "/api/me/lang" || strings.HasPrefix(p, "/api/me/2fa") || strings.HasPrefix(p, "/api/auth/") || p == "/api/settings/public" || p == "/api/settings"
}

// viewerSelfService: satu-satunya penulisan yang boleh dilakukan akun hanya-baca, semuanya hanya menyangkut akunnya sendiri.
func viewerSelfService(p string) bool {
	return p == "/api/auth/logout" || p == "/api/auth/stepup" || p == "/api/me/password" || p == "/api/me/lang" || p == "/api/me/profile" || strings.HasPrefix(p, "/api/me/2fa/") || p == "/api/me/devices/revoke" ||
		p == "/api/me/sessions/revoke" || p == "/api/me/sessions/revoke-others" || p == "/api/security/new-logins/ack" ||
		p == "/api/alerts/read"
}
