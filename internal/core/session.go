package core

import (
	"crypto/subtle"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// TokenAllowed: routes that may never be called with a token.
func TokenAllowed(method, path string) bool {
	switch {
	case strings.HasPrefix(path, "/api/auth/"), strings.HasPrefix(path, "/api/me/"), strings.HasPrefix(path, "/api/security/"):
		return false
	case strings.HasSuffix(path, "/creds"), strings.HasSuffix(path, "/env"):
		return false
	case strings.HasPrefix(path, "/api/accounts"), strings.HasPrefix(path, "/api/roles"), strings.HasPrefix(path, "/api/dbroot"), strings.HasPrefix(path, "/api/notify"), strings.HasPrefix(path, "/api/menubar"):
		return false
	case strings.HasPrefix(path, "/api/public/"), strings.HasSuffix(path, "/public/fixed"): // the domain of the owner and the addresses on it
		return false
	case strings.HasSuffix(path, "/preview/net"): // lets a copy with real data and real keys reach other services
		return false
	case method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/hw/"), method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/exposure/"), method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/clean/"):
		return false
	case method != "GET" && method != "HEAD" && strings.Contains(path, "/dbusers"):
		return false
	case method != "GET" && method != "HEAD" && strings.HasPrefix(path, "/api/restore/"): // accepts a private key and runs project code
		return false
	case method != "GET" && method != "HEAD" && adminHands(path):
		return false
	case path == "/api/sys/folder", path == "/api/backups/folders/browse": // names from the home folder
		return false
	}
	return true
}

// adminHands: mutating routes whose handler serves only an admin in the browser (AdminOnly or HumanOnly): history, the audit trail, reminders, and disks. They are
// listed here so that they are not advertised to a token that is certain to be rejected.
func adminHands(path string) bool {
	for _, p := range []string{"/api/jobs/", "/api/alerts/", "/api/history/", "/api/audit/", "/api/docker/location/", "/api/repos/", "/api/pkgs/", "/api/traffic/"} {
		if strings.HasPrefix(path, p) {
			return true
		}
	}
	return path == "/api/sys/drive" || path == "/api/sys/vol/scan"
}

// operateRoutes: mutating routes that work with an "operate" token because their handler does not ask for the password again. The value lists action names when
// only some of the actions on that route do not ask for it. TestTokenScopeMatchesTheHandlers compares this with the handlers.
var operateRoutes = map[string][]string{
	"/api/sites": nil, "/api/sites/new": nil, "/api/sites/{name}/settings": settingsParts, "/api/sites/{name}/public/off": nil, "/api/sites/{name}/public/https": {"on"}, "/api/sites/{name}/isolate/on": nil, "/api/sites/{name}/isolate/revoke": nil, "/api/sites/{name}/{action}": {"enable"}, "/api/sites/{name}/preview/keep": nil,
	"/api/deploy/key": nil, "/api/deploy/host/check": nil,
	"/api/db": nil, "/api/db/{engine}/{name}/dump": nil, "/api/settings": nil,
	"/api/php/default": nil, "/api/php/{version}/install": nil, "/api/runtime/{tool}/{version}/install": nil, "/api/runtime/{tool}/{version}/use": nil,
	"/api/tasks/{kind}/{name}/restart": nil, "/api/services/{id}/{action}": {"start"},
	"/api/docker/power": {"start"}, "/api/docker/containers/{id}/{action}": {"start", "stop", "restart"},
	"/api/packages/remove/preview": nil, "/api/packages/autoremove/preview": nil, "/api/sys/disk/recount": nil,
	"/api/domain/check": nil, "/api/doh/test": nil, "/api/firewall/confirm": nil, "/api/setup/card": nil,
	"/api/warp/connect": nil, "/api/warp/disconnect": nil, "/api/warp/ip": nil, "/api/waf/auto/look": nil, "/api/waf/lists/update": nil, "/api/tun/{action}": {"off"}, "/api/egress/{id}/{action}": {"test", "delay"},
}

// settingsParts: the fields of the settings of a site that can be changed without the password. The other two, mode and target, are its kind and its folder or port.
var settingsParts = []string{"php", "preset", "rewrites", "max_body_mb", "read_timeout_s", "force_https", "gzip", "aliases", "public_ack", "auth", "allow_ips", "replace"}

// readRoutes: reader routes where part of the content needs a "full" token. Listed is the part a "read" token may have (the kind value for site logs).
var readRoutes = map[string][]string{"/api/sites/{name}/logs": {"access", "error"}}

// fullReads: reader routes that need a "full" token as a whole. What a worker, a cron job or a container prints can hold visitor data, like the log of an app,
// and the script of a task can hold a password. Slow queries come from the log of an app too, although their values are masked. The example file of a project
// (/api/sites/app) sometimes holds a real key, by mistake of its author.
var fullReads = map[string]bool{"/api/tasks/{kind}/{name}": true, "/api/tasks/{kind}/{name}/logs": true, "/api/tasks/{kind}/{name}/runs": true, "/api/sites/{name}/queue": true, "/api/docker/containers/{id}/logs": true, "/api/docker/compose/{project}/logs": true, "/api/db/{engine}/slow": true, "/api/sites/app": true}

// AppLogRefusal: logs written by an app can hold visitor data and pieces of queries, so they are for admins only, and through a token only for scope full.
// "" means allowed.
func AppLogRefusal(ss *store.Session) string {
	switch {
	case ss == nil || ss.Role == store.RoleViewer: // a limited account only gets here for a site of its own (operatorRoutes)
		return "hanya admin"
	case ss.Via == "token" && ss.Scope != "full":
		return "aksi ini butuh token tingkat 'full'"
	}
	return ""
}

// AppLogOK answers 403 itself when this session may not read the log of an app.
func AppLogOK(w http.ResponseWriter, ss *store.Session) bool {
	why := AppLogRefusal(ss)
	if why != "" {
		WriteError(w, 403, why)
	}
	return why == ""
}

// TokenScope: the lowest token scope for this route pattern ("" = closed to tokens), and the action names when that scope is enough for only some of the
// actions (the rest need "full").
func TokenScope(method, path string) (string, []string) {
	switch {
	case !TokenAllowed(method, path):
		return "", nil
	case (method == "GET" || method == "HEAD") && fullReads[path]:
		return "full", nil
	case method == "GET" || method == "HEAD":
		return "read", readRoutes[path]
	}
	if only, ok := operateRoutes[path]; ok {
		return "operate", only
	}
	return "full", nil
}

// bearer reads "Authorization: Bearer <token>". It returns nil + a code when the token is not valid.
func (a *App) bearer(r *http.Request) (*store.Session, int) {
	ip, now := a.ClientIP(r), a.Now()
	ss := a.Store.TokenSession(strings.TrimSpace(strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")), ip, now)
	if ss != nil {
		return ss, 0 // a valid token is not locked out by another script on the same computer; a random 256-bit token cannot be guessed
	}
	// Separate from the login counts, so that an expired token does not lock the sign-in form. Above the limit nothing more is written to the audit trail.
	if _, ok := a.Store.TakeAttempts([]store.Limit{{Key: "tok:" + ip, Max: MaxPerIP * 3}}, now.Add(-LockWindow), now); !ok {
		return nil, 429
	}
	a.Store.Audit("token", store.TokenFailAction, "", ip, now)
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

// idleOf reads X-Idle: the seconds since the last input on the page, sent by the UI with every request. The UI refreshes its own data every few seconds;
// without this information a tab that was left open looks as if it is in use all the time, and its limit (Store.IdleTTL) never applies.
func idleOf(r *http.Request) time.Duration {
	n, err := strconv.Atoi(r.Header.Get("X-Idle"))
	if err != nil || n < 0 {
		return 0
	}
	return time.Duration(min(n, 86400)) * time.Second
}

// sessionHeaders tells the UI in every answer when this session ends: X-Idle-Limit = the idle limit that applies now (seconds), and X-Session-Left = what
// remains until the absolute limit. The UI uses them to warn before signing out; a limit that an admin has just changed reaches all tabs and devices without
// reloading the page.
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
		if ss != nil && ss.Limited() {
			a.copyAccess(ss)
			if ss.Via == "token" || ss.Stage == "full" && !operatorMay(rt, r, ss) { // such an account has no tokens
				WriteError(w, 403, "tidak termasuk akses akun ini")
				return
			}
		}
		if ss != nil && ss.Via == "token" {
			if !TokenAllowed(r.Method, r.URL.Path) {
				WriteError(w, 403, "tidak tersedia lewat token API")
				return
			}
			if r.Method != "GET" && r.Method != "HEAD" {
				if ss.Scope == "read" {
					WriteError(w, 403, "token hanya-baca")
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

// RequireStepUp is used by destructive actions. It answers the request itself and returns false when the password has to be entered again, or when a token
// has a lower scope than full.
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

// mustChangeOK: an account with a temporary password may only change the password, set up 2FA, and choose its language.
func mustChangeOK(p string) bool {
	return p == "/api/me" || p == "/api/me/password" || p == "/api/me/lang" || strings.HasPrefix(p, "/api/me/2fa") || strings.HasPrefix(p, "/api/auth/") || p == "/api/settings/public" || p == "/api/settings"
}

// viewerSelfService: the only writes that a read-only account may make; all of them concern only its own account.
func viewerSelfService(p string) bool {
	return p == "/api/auth/logout" || p == "/api/auth/stepup" || p == "/api/me/password" || p == "/api/me/lang" || p == "/api/me/profile" || strings.HasPrefix(p, "/api/me/2fa/") || p == "/api/me/devices/revoke" ||
		p == "/api/me/sessions/revoke" || p == "/api/me/sessions/revoke-others" || p == "/api/security/new-logins/ack" ||
		p == "/api/alerts/read"
}
