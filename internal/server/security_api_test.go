package server_test

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/auth"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const (
	uaMac    = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
	uaLinux  = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
	uaIPhone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)

// Lab palsu: daftar perangkat tailnet (termasuk entri jahat yang harus dibuang) dan nginx test/reload yang bisa digagalkan.
const fakeSec = `D=$(dirname "$0")
case "$1 $2" in
"tailscale devices") printf '{"devices":[{"name":"mini","dns":"mini.ts.net.","os":"macOS","ips":["100.64.0.10","fd7a:115c:a1e0::a"],"online":true,"self":true},{"name":"laptop","dns":"laptop.ts.net","os":"linux","ips":["100.64.0.20"],"online":true,"self":false},{"name":"phone","dns":"","os":"iOS","ips":["100.64.0.30","fd7a:115c:a1e0::1e"],"online":false,"self":false},{"name":"jahat;\\n allow all","ips":["8.8.8.8"]}],"error":null}';;
"nginx test") [ -f "$D/fail_test" ] && { echo "nginx: [emerg] salah"; exit 1; }; echo "test ok";;
"nginx reload") [ -f "$D/fail_reload" ] && { echo "reload gagal"; exit 1; }; echo "reload ok";;
*) echo "ok $1 $2";;
esac`

type secEnv struct {
	app     *core.App
	home    string
	now     func() time.Time
	advance func(time.Duration)
	code    func(int) string
	calls   func() string
	h       http.Handler
}

func newSecEnv(t *testing.T) *secEnv {
	t.Helper()
	o := testenv.NewOpsEnv(t, fakeSec)
	o.App.NginxDir = filepath.Join(o.Home, "nginx")
	o.App.TLD = "lab"
	os.MkdirAll(filepath.Join(o.App.NginxDir, "snippets"), 0o755)
	return &secEnv{app: o.App, home: o.Home, now: o.Now, advance: o.Advance, code: o.Code, calls: o.Calls, h: server.Handler(o.App)}
}

// do: permintaan dengan IP klien dan User-Agent pilihan (lewat nginx di loopback: X-Forwarded-For).
func (s *secEnv) do(method, path, body, cookie, csrf, ip, ua string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.RemoteAddr = "127.0.0.1:50000"
	r.Header.Set("X-Forwarded-For", ip)
	r.Header.Set("User-Agent", ua)
	r.Header.Set("Origin", "https://panel.lab")
	if cookie != "" {
		r.Header.Set("Cookie", core.CookieName+"="+cookie)
	}
	if csrf != "" {
		r.Header.Set("X-CSRF-Token", csrf)
	}
	w := httptest.NewRecorder()
	s.h.ServeHTTP(w, r)
	return w
}

// login lengkap (kata sandi + TOTP) dari ip/ua tertentu; waktu dimajukan supaya kode TOTP baru.
func (s *secEnv) login(t *testing.T, ip, ua string) (string, string) {
	t.Helper()
	s.advance(31 * time.Second)
	w1 := s.do("POST", "/api/auth/login", testenv.LoginBody, "", "", ip, ua)
	if w1.Code != 200 {
		t.Fatalf("login: %d %s", w1.Code, w1.Body)
	}
	w2 := s.do("POST", "/api/auth/totp", `{"code":"`+s.code(0)+`"}`, testenv.CookieOf(w1), testenv.CsrfOf(w1), ip, ua)
	if w2.Code != 200 {
		t.Fatalf("totp: %d %s", w2.Code, w2.Body)
	}
	return testenv.CookieOf(w2), testenv.CsrfOf(w2)
}

func (s *secEnv) stepup(t *testing.T, ck, cs, ip string) {
	t.Helper()
	if w := s.do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, ck, cs, ip, ""); w.Code != 200 {
		t.Fatalf("stepup: %d %s", w.Code, w.Body)
	}
}

func (s *secEnv) actions() []string {
	out := []string{}
	for _, r := range s.app.Store.RecentAudit(200) {
		out = append(out, r.Action+"|"+r.Detail)
	}
	return out
}

func hasAudit(list []string, prefix string) bool {
	for _, a := range list {
		if strings.HasPrefix(a, prefix) {
			return true
		}
	}
	return false
}

type sessResp struct {
	Sessions []struct {
		ID       int64  `json:"id"`
		Browser  string `json:"browser"`
		OS       string `json:"os"`
		IP       string `json:"ip"`
		Device   string `json:"device"`
		Created  int64  `json:"created"`
		LastSeen int64  `json:"last_seen"`
		Current  bool   `json:"current"`
	} `json:"sessions"`
	TailnetError *string `json:"tailnet_error"`
}

func (s *secEnv) sessions(t *testing.T, ck, ip string) sessResp {
	t.Helper()
	w := s.do("GET", "/api/me/sessions", "", ck, "", ip, "")
	if w.Code != 200 {
		t.Fatalf("sessions: %d %s", w.Code, w.Body)
	}
	var r sessResp
	if err := json.Unmarshal(w.Body.Bytes(), &r); err != nil {
		t.Fatal(err)
	}
	return r
}

func TestSessionsListShowsDeviceAndRevokeRules(t *testing.T) {
	s := newSecEnv(t)
	ckA, csA := s.login(t, "100.64.0.20", uaLinux)
	ckB, _ := s.login(t, "100.64.0.30", uaIPhone)
	ckC, _ := s.login(t, "192.168.1.9", uaMac)

	r := s.sessions(t, ckA, "100.64.0.20")
	if len(r.Sessions) != 4 { // + sesi dari NewOpsEnv
		t.Fatalf("jumlah sesi: %+v", r.Sessions)
	}
	var cur, phone, lan, curID int64
	for _, x := range r.Sessions {
		switch {
		case x.Current:
			cur++
			curID = x.ID
			if x.Browser != "Chrome" || x.OS != "Linux" || x.Device != "laptop" || x.IP != "100.64.0.20" {
				t.Errorf("sesi ini: %+v", x)
			}
		case x.IP == "100.64.0.30":
			phone = x.ID
			if x.Device != "phone" || x.OS != "iOS" || x.Browser != "Safari" {
				t.Errorf("sesi iPhone: %+v", x)
			}
		case x.IP == "192.168.1.9":
			lan = x.ID
			if x.Device != "" || x.OS != "macOS" {
				t.Errorf("IP di luar tailnet tidak boleh diberi nama perangkat: %+v", x)
			}
		}
	}
	if cur != 1 || phone == 0 || lan == 0 {
		t.Fatalf("penanda sesi: cur=%d phone=%d lan=%d", cur, phone, lan)
	}

	// Sesi yang sedang dipakai tidak bisa dikeluarkan dari daftar (bahkan sebelum verifikasi ulang).
	if w := s.do("POST", "/api/me/sessions/revoke", `{"id":`+strconv.FormatInt(curID, 10)+`}`, ckA, csA, "100.64.0.20", ""); w.Code != 400 || !strings.Contains(w.Body.String(), "Keluar") {
		t.Fatalf("revoke sesi sendiri: %d %s", w.Code, w.Body)
	}
	// Butuh verifikasi ulang.
	if w := s.do("POST", "/api/me/sessions/revoke", `{"id":`+strconv.FormatInt(phone, 10)+`}`, ckA, csA, "100.64.0.20", ""); w.Code != 403 || !strings.Contains(w.Body.String(), "kata sandi ulang") {
		t.Fatalf("revoke tanpa stepup: %d %s", w.Code, w.Body)
	}
	s.stepup(t, ckA, csA, "100.64.0.20")
	if w := s.do("POST", "/api/me/sessions/revoke", `{"id":`+strconv.FormatInt(phone, 10)+`}`, ckA, csA, "100.64.0.20", ""); w.Code != 200 {
		t.Fatalf("revoke: %d %s", w.Code, w.Body)
	}
	if w := s.do("GET", "/api/me", "", ckB, "", "100.64.0.30", ""); w.Code != 401 {
		t.Fatalf("sesi yang dikeluarkan masih hidup: %d", w.Code)
	}
	if w := s.do("POST", "/api/me/sessions/revoke", `{"id":`+strconv.FormatInt(phone, 10)+`}`, ckA, csA, "100.64.0.20", ""); w.Code != 404 {
		t.Fatalf("revoke ulang: %d", w.Code)
	}
	if !hasAudit(s.actions(), "session_revoke|Safari di iOS, 100.64.0.30") {
		t.Fatalf("audit revoke: %v", s.actions())
	}

	// Keluarkan semua kecuali ini.
	w := s.do("POST", "/api/me/sessions/revoke-others", `{}`, ckA, csA, "100.64.0.20", "")
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"revoked":2`) {
		t.Fatalf("revoke-others: %d %s", w.Code, w.Body)
	}
	if w := s.do("GET", "/api/me", "", ckC, "", "192.168.1.9", ""); w.Code != 401 {
		t.Fatalf("sesi lain masih hidup: %d", w.Code)
	}
	if r := s.sessions(t, ckA, "100.64.0.20"); len(r.Sessions) != 1 || !r.Sessions[0].Current {
		t.Fatalf("sisa sesi: %+v", r.Sessions)
	}
	if !hasAudit(s.actions(), "session_revoke_others|2 sesi") {
		t.Fatalf("audit revoke-others: %v", s.actions())
	}
}

func TestSessionsOtherUserAndTokenCannotTouch(t *testing.T) {
	s := newSecEnv(t)
	ck, cs := s.login(t, "100.64.0.20", uaLinux)
	st := s.app.Store
	if !st.CreateAccount("budi", crypto.HashPassword("kata-sandi-budi-123"), []byte{}, "viewer", s.now().Unix()) {
		t.Fatal("buat akun")
	}
	u := st.GetUser("budi")
	_, other := st.NewSession(u.ID, "full", s.now())
	var rowid int64
	st.DB.QueryRow("SELECT rowid FROM sessions WHERE id=?", other.ID).Scan(&rowid)
	s.stepup(t, ck, cs, "100.64.0.20")
	if w := s.do("POST", "/api/me/sessions/revoke", `{"id":`+strconv.FormatInt(rowid, 10)+`}`, ck, cs, "100.64.0.20", ""); w.Code != 404 {
		t.Fatalf("sesi akun lain tidak boleh disentuh: %d", w.Code)
	}
	if st.GetSession("x", s.now(), 0) != nil {
		t.Fatal("tak terduga")
	}
	var n int
	st.DB.QueryRow("SELECT COUNT(*) FROM sessions WHERE id=?", other.ID).Scan(&n)
	if n != 1 {
		t.Fatal("sesi akun lain terhapus")
	}
	for _, p := range []string{"/api/me/sessions", "/api/security/logins", "/api/security/panel-access", "/api/security/new-logins"} {
		if core.TokenAllowed("GET", p) {
			t.Errorf("%s tidak boleh lewat token", p)
		}
	}
}

type loginsResp struct {
	Rows []struct {
		ID      int64  `json:"id"`
		User    string `json:"user"`
		Result  string `json:"result"`
		Browser string `json:"browser"`
		OS      string `json:"os"`
		IP      string `json:"ip"`
		Device  string `json:"device"`
	} `json:"rows"`
	Next     int64 `json:"next"`
	Total    int   `json:"total"`
	AllUsers bool  `json:"all_users"`
}

func (s *secEnv) logins(t *testing.T, ck, q string) loginsResp {
	t.Helper()
	w := s.do("GET", "/api/security/logins"+q, "", ck, "", "100.64.0.20", "")
	if w.Code != 200 {
		t.Fatalf("logins%s: %d %s", q, w.Code, w.Body)
	}
	var r loginsResp
	if err := json.Unmarshal(w.Body.Bytes(), &r); err != nil {
		t.Fatal(err)
	}
	return r
}

func TestLoginHistoryResultsFilterAndScope(t *testing.T) {
	s := newSecEnv(t)
	st := s.app.Store
	old := s.now().Add(-100 * 24 * time.Hour)
	st.Audit("admin", "login_ok", "Firefox · Linux", "100.64.0.20", old) // di luar 90 hari
	ck, cs := s.login(t, "100.64.0.20", uaLinux)
	s.do("POST", "/api/auth/login", `{"name":"admin","password":"salah-salah-salah"}`, "", "", "100.64.0.30", uaIPhone)
	s.do("POST", "/api/auth/login", `{"name":"tamu","password":"salah-salah-salah"}`, "", "", "192.168.1.9", uaMac)
	w1 := s.do("POST", "/api/auth/login", testenv.LoginBody, "", "", "100.64.0.30", uaIPhone)
	s.do("POST", "/api/auth/totp", `{"code":"000000"}`, testenv.CookieOf(w1), testenv.CsrfOf(w1), "100.64.0.30", uaIPhone)
	s.do("POST", "/api/auth/logout", `{}`, ck, cs, "100.64.0.20", uaLinux)
	ck, _ = s.login(t, "100.64.0.20", uaLinux)

	all := s.logins(t, ck, "")
	got := []string{}
	for _, r := range all.Rows {
		got = append(got, r.Result+"/"+r.User+"/"+r.IP)
	}
	want := []string{"ok/admin/100.64.0.20", "logout/admin/100.64.0.20", "fail_totp/admin/100.64.0.30", "fail_password/tamu/192.168.1.9", "fail_password/admin/100.64.0.30", "ok/admin/100.64.0.20", "ok/admin/100.64.0.20"}
	if strings.Join(got, " ") != strings.Join(want, " ") || !all.AllUsers {
		t.Fatalf("riwayat:\n got %v\nwant %v", got, want)
	}
	if r := all.Rows[2]; r.Device != "phone" || r.Browser != "Safari" || r.OS != "iOS" {
		t.Errorf("baris 2FA gagal: %+v", r)
	}
	if r := all.Rows[3]; r.Device != "" || r.OS != "macOS" {
		t.Errorf("IP non-tailnet: %+v", r)
	}
	if f := s.logins(t, ck, "?result=fail"); f.Total != 3 {
		t.Errorf("filter gagal: %+v", f)
	}
	if f := s.logins(t, ck, "?result=logout"); f.Total != 1 {
		t.Errorf("filter keluar: %+v", f)
	}
	if w := s.do("GET", "/api/security/logins?result=apa", "", ck, "", "100.64.0.20", ""); w.Code != 400 {
		t.Errorf("filter tak dikenal: %d", w.Code)
	}
	p1 := s.logins(t, ck, "?limit=3")
	if len(p1.Rows) != 3 || p1.Next == 0 {
		t.Fatalf("halaman 1: %+v", p1)
	}
	p2 := s.logins(t, ck, "?limit=3&cursor="+strconv.FormatInt(p1.Next, 10))
	if len(p2.Rows) != 3 || p2.Rows[0].ID >= p1.Rows[2].ID {
		t.Fatalf("halaman 2: %+v", p2)
	}

	// Akun hanya-baca hanya melihat riwayatnya sendiri.
	st.DB.Exec("UPDATE users SET role='viewer'")
	v := s.logins(t, ck, "")
	if v.AllUsers {
		t.Error("viewer tidak boleh melihat semua akun")
	}
	for _, r := range v.Rows {
		if r.User != "admin" {
			t.Errorf("viewer melihat akun lain: %+v", r)
		}
	}
}

func TestNewDeviceLoginAlertOncePerDevice(t *testing.T) {
	s := newSecEnv(t)
	st := s.app.Store
	// Login pertama (NewOpsEnv, dari 100.64.0.20) menjadi patokan: tidak ada peringatan.
	if n := st.NewLogins(0, ""); len(n) != 0 {
		t.Fatalf("login pertama tidak boleh dianggap perangkat baru: %+v", n)
	}
	s.login(t, "100.64.0.20", uaLinux)
	s.login(t, "100.64.0.30", uaIPhone)
	s.login(t, "100.64.0.30", uaIPhone) // perangkat sama: tidak dua kali
	n := st.NewLogins(0, "")
	if len(n) != 1 || n[0].IP != "100.64.0.30" || n[0].User != "admin" {
		t.Fatalf("login baru: %+v", n)
	}
	in := auth.LoginInputsNow(s.app)
	fs := auth.LoginFindings(in)
	if len(fs) != 1 || fs[0].Code != "login.new" || fs[0].Args["src"] != "phone (100.64.0.30)" || fs[0].Args["os"] != "iOS" {
		t.Fatalf("temuan: %+v", fs)
	}
	ck, cs := s.login(t, "100.64.0.20", uaLinux)
	if w := s.do("GET", "/api/alerts", "", ck, "", "100.64.0.20", ""); !strings.Contains(w.Body.String(), `"login-new-`) || !strings.Contains(w.Body.String(), `"#/keamanan"`) {
		t.Fatalf("alerts: %s", w.Body)
	}
	w := s.do("GET", "/api/security/new-logins", "", ck, "", "100.64.0.20", "")
	if !strings.Contains(w.Body.String(), `"device":"phone"`) {
		t.Fatalf("new-logins: %s", w.Body)
	}
	if w := s.do("POST", "/api/security/new-logins/ack", `{"id":`+strconv.FormatInt(n[0].ID, 10)+`}`, ck, cs, "100.64.0.20", ""); w.Code != 200 {
		t.Fatalf("ack: %d %s", w.Code, w.Body)
	}
	if len(st.NewLogins(0, "")) != 0 || len(auth.LoginFindings(auth.LoginInputsNow(s.app))) != 0 {
		t.Fatal("ack tidak menghapus peringatan")
	}
	// Setelah 24 jam peringatan hilang sendiri.
	st.NoteLogin("admin", "100.64.0.40", "", s.now())
	if len(auth.LoginFindings(auth.LoginInputsNow(s.app))) != 1 {
		t.Fatal("login baru kedua")
	}
	s.advance(store.LoginNewWindow + time.Minute)
	if f := auth.LoginFindings(auth.LoginInputsNow(s.app)); len(f) != 0 {
		t.Fatalf("peringatan lama masih tampil: %+v", f)
	}
}

func TestNoteLoginSeedsFromAuditHistory(t *testing.T) {
	st, err := store.OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Unix(1_800_000_000, 0)
	st.Audit("ani", "login_ok", "", "100.64.0.20", now.Add(-48*time.Hour))
	st.Audit("ani", "login_fail", "", "100.64.0.99", now.Add(-47*time.Hour))
	if st.NoteLogin("ani", "100.64.0.20", "", now) {
		t.Fatal("IP lama dari audit bukan perangkat baru")
	}
	if !st.NoteLogin("ani", "100.64.0.99", "", now) {
		t.Fatal("IP yang hanya pernah gagal login adalah perangkat baru")
	}
	if st.NoteLogin("budi", "100.64.0.50", "", now) {
		t.Fatal("akun tanpa riwayat: login pertama hanya patokan")
	}
	if n, err := st.VerifyAudit(); err != nil || n != 2 {
		t.Fatalf("rantai audit: %d %v", n, err)
	}
}

func TestLoginFailureFindings(t *testing.T) {
	now := time.Unix(1_800_000_000, 0)
	if f := auth.LoginFindings(auth.LoginInputs{Now: now, Fails: store.LoginFailStats{Fails: 4}}); len(f) != 0 {
		t.Fatalf("4 gagal belum peringatan: %+v", f)
	}
	f := auth.LoginFindings(auth.LoginInputs{Now: now, Fails: store.LoginFailStats{Fails: 5, LastIP: "100.64.0.30", LastUser: "admin"}, Names: map[string]string{"100.64.0.30": "phone"}})
	if len(f) != 1 || f[0].Level != "warn" || f[0].Code != "login.failures" || !strings.Contains(f[0].Detail, "phone (100.64.0.30)") {
		t.Fatalf("5 gagal: %+v", f)
	}
	f = auth.LoginFindings(auth.LoginInputs{Now: now, Fails: store.LoginFailStats{Fails: 1, Locked: 1, LastIP: "192.168.1.9", LastUser: "tamu"}})
	if len(f) != 1 || f[0].Level != "bad" || f[0].Code != "login.locked" || f[0].ID != "login-fail" {
		t.Fatalf("terkunci: %+v", f)
	}

	// Lewat HTTP: 5 kata sandi salah -> akun terkunci -> peringatan "bad"; setelah 15 menit hilang.
	s := newSecEnv(t)
	for i := 0; i < 6; i++ {
		s.do("POST", "/api/auth/login", `{"name":"admin","password":"salah-salah-salah"}`, "", "", "192.168.1.9", uaMac)
	}
	fs := auth.LoginFindings(auth.LoginInputsNow(s.app))
	if len(fs) != 1 || fs[0].Code != "login.locked" || fs[0].Args["n"] != 5 || fs[0].Args["src"] != "192.168.1.9" {
		t.Fatalf("temuan: %+v", fs)
	}
	if !hasAudit(s.actions(), "login_locked|Safari · macOS") || !hasAudit(s.actions(), "login_fail|Safari · macOS") {
		t.Fatalf("audit gagal/terkunci tanpa browser: %v", s.actions())
	}
	s.advance(16 * time.Minute)
	if fs := auth.LoginFindings(auth.LoginInputsNow(s.app)); len(fs) != 0 {
		t.Fatalf("peringatan harus hilang setelah jendela: %+v", fs)
	}
	if n, err := s.app.Store.VerifyAudit(); err != nil || n == 0 {
		t.Fatalf("rantai audit: %d %v", n, err)
	}
}

// ---------- daftar perangkat yang boleh membuka panel ----------

func (s *secEnv) panelConf(include string) {
	inc := "    include " + filepath.Join(s.app.NginxDir, "snippets", include) + ";\n"
	c := "server {\n    listen 80;\n    server_name panel.lab;\n" + inc + "    return 301 https://$host$request_uri;\n}\nserver {\n    listen 443 ssl;\n    server_name panel.lab;\n" + inc + "    location / { proxy_pass http://127.0.0.1:9100; }\n}\n"
	os.WriteFile(filepath.Join(s.home, "sites", "panel.conf"), []byte(c), 0o644)
}

func (s *secEnv) snippet() string {
	b, _ := os.ReadFile(filepath.Join(s.app.NginxDir, "snippets", "panel_devices.conf"))
	return string(b)
}

type paResp struct {
	Mode    string `json:"mode"`
	SHA     string `json:"sha"`
	Exists  bool   `json:"exists"`
	Custom  int    `json:"custom"`
	Devices []struct {
		Name    string   `json:"name"`
		IPs     []string `json:"ips"`
		Self    bool     `json:"self"`
		Allowed bool     `json:"allowed"`
		Partial bool     `json:"partial"`
		Client  bool     `json:"client"`
	} `json:"devices"`
	Others []struct {
		IP string `json:"ip"`
	} `json:"others"`
	ClientDevice string `json:"client_device"`
}

func (s *secEnv) pa(t *testing.T, ck string) paResp {
	t.Helper()
	w := s.do("GET", "/api/security/panel-access", "", ck, "", "100.64.0.20", "")
	if w.Code != 200 {
		t.Fatalf("panel-access: %d %s", w.Code, w.Body)
	}
	var r paResp
	if err := json.Unmarshal(w.Body.Bytes(), &r); err != nil {
		t.Fatal(err)
	}
	return r
}

func TestPanelAccessStatusAndGuards(t *testing.T) {
	s := newSecEnv(t)
	s.panelConf("panel_devices.conf")
	os.WriteFile(filepath.Join(s.app.NginxDir, "snippets", "panel_devices.conf"), []byte("allow 127.0.0.1;\nallow ::1;\nallow 100.64.0.10;\nallow fd7a:115c:a1e0::a;\nallow 100.64.0.20;  # laptop\nallow 100.64.0.30;\nallow 100.100.1.1; # lama\ndeny all;\n"), 0o644)
	ck, cs := s.login(t, "100.64.0.20", uaLinux)
	st := s.pa(t, ck)
	if st.Mode != "devices" || !st.Exists || st.SHA == "" || st.ClientDevice != "laptop" || st.Custom != 0 {
		t.Fatalf("status: %+v", st)
	}
	if len(st.Devices) != 3 || !st.Devices[0].Self || st.Devices[0].Name != "mini" {
		t.Fatalf("perangkat (mesin ini dulu, entri jahat dibuang): %+v", st.Devices)
	}
	byName := map[string]int{}
	for i, d := range st.Devices {
		byName[d.Name] = i
	}
	if d := st.Devices[byName["phone"]]; !d.Partial || d.Allowed {
		t.Errorf("phone hanya IPv4 yang diizinkan: %+v", d)
	}
	if d := st.Devices[byName["laptop"]]; !d.Allowed || !d.Client {
		t.Errorf("laptop: %+v", d)
	}
	if len(st.Others) != 1 || st.Others[0].IP != "100.100.1.1" {
		t.Errorf("alamat lain: %+v", st.Others)
	}

	before := s.snippet()
	post := func(body string) *httptest.ResponseRecorder {
		return s.do("POST", "/api/security/panel-access", body, ck, cs, "100.64.0.20", "")
	}
	for _, c := range []struct{ body, want string }{
		{`{"ips":[],"sha":"` + st.SHA + `"}`, "minimal satu"},
		{`{"ips":["8.8.8.8"],"sha":"` + st.SHA + `"}`, "ditolak"},
		{`{"ips":["0.0.0.0/0"],"sha":"` + st.SHA + `"}`, "ditolak"},
		{`{"ips":["100.64.0.20; allow all"],"sha":"` + st.SHA + `"}`, "ditolak"},
		{`{"ips":["100.64.0.30"],"sha":"` + st.SHA + `"}`, "tidak ada di daftar"}, // anti-lockout: laptop (perangkat ini) tidak dicentang
	} {
		if w := post(c.body); w.Code != 400 || !strings.Contains(w.Body.String(), c.want) {
			t.Errorf("%s -> %d %s", c.body, w.Code, w.Body)
		}
	}
	if w := post(`{"ips":["100.64.0.20"],"sha":"` + st.SHA + `"}`); w.Code != 403 || !strings.Contains(w.Body.String(), "kata sandi ulang") {
		t.Fatalf("tanpa stepup: %d %s", w.Code, w.Body)
	}
	s.stepup(t, ck, cs, "100.64.0.20")
	if w := post(`{"ips":["100.64.0.20"],"sha":"basi"}`); w.Code != 409 {
		t.Fatalf("sha basi: %d %s", w.Code, w.Body)
	}
	if s.snippet() != before || strings.Contains(s.calls(), "[nginx]") {
		t.Fatalf("penolakan tidak boleh menulis atau memanggil nginx: %s", s.calls())
	}

	// Gagal nginx -t: berkas lama dipulihkan.
	os.WriteFile(filepath.Join(s.home, "fail_test"), nil, 0o644)
	if w := post(`{"ips":["100.64.0.20","fd7a:115c:a1e0::1e","100.64.0.30"],"sha":"` + st.SHA + `"}`); w.Code != 422 || !strings.Contains(w.Body.String(), "dipulihkan") {
		t.Fatalf("nginx -t gagal: %d %s", w.Code, w.Body)
	}
	if s.snippet() != before {
		t.Fatal("rollback nginx -t gagal")
	}
	os.Remove(filepath.Join(s.home, "fail_test"))
	// Gagal reload: dipulihkan dan reload diulang.
	os.WriteFile(filepath.Join(s.home, "fail_reload"), nil, 0o644)
	if w := post(`{"ips":["100.64.0.20"],"sha":"` + st.SHA + `"}`); w.Code != 422 {
		t.Fatalf("reload gagal: %d %s", w.Code, w.Body)
	}
	if s.snippet() != before || strings.Count(s.calls(), "[nginx][reload]") != 2 {
		t.Fatalf("rollback reload: %s", s.calls())
	}
	os.Remove(filepath.Join(s.home, "fail_reload"))

	// Berhasil: loopback + Mac mini selalu ada, perangkat terpilih bernama, cadangan bertanggal, audit.
	w := post(`{"ips":["100.64.0.20","100.64.0.30","fd7a:115c:a1e0::1e"],"sha":"` + st.SHA + `"}`)
	if w.Code != 200 {
		t.Fatalf("apply: %d %s", w.Code, w.Body)
	}
	got := s.snippet()
	for _, want := range []string{"allow 127.0.0.1;\n", "allow ::1;\n", "allow 100.64.0.10;  # mini (mesin ini)\n", "allow fd7a:115c:a1e0::a;", "allow 100.64.0.20;  # laptop\n", "allow fd7a:115c:a1e0::1e;  # phone\n", "deny all;\n"} {
		if !strings.Contains(got, want) {
			t.Errorf("snippet tanpa %q:\n%s", want, got)
		}
	}
	if strings.Contains(got, "100.100.1.1") || !strings.HasSuffix(got, "deny all;\n") {
		t.Errorf("snippet:\n%s", got)
	}
	baks, _ := filepath.Glob(filepath.Join(s.app.NginxDir, "panel_devices.conf.bak-*"))
	if len(baks) == 0 {
		t.Fatal("tidak ada cadangan")
	}
	if b, _ := os.ReadFile(baks[len(baks)-1]); string(b) != before {
		t.Fatal("isi cadangan salah")
	}
	if !hasAudit(s.actions(), "panel_access_set|3 perangkat: laptop, phone, phone") {
		t.Fatalf("audit: %v", s.actions())
	}
	if after := s.pa(t, ck); after.SHA == st.SHA || len(after.Others) != 0 {
		t.Fatalf("status setelah apply: %+v", after)
	}

	// Viewer dan permintaan dari loopback (Mac mini sendiri).
	s.app.Store.DB.Exec("UPDATE users SET role='viewer'")
	if w := s.do("GET", "/api/security/panel-access", "", ck, "", "100.64.0.20", ""); w.Code != 403 {
		t.Fatalf("viewer: %d", w.Code)
	}
}

func TestPanelAccessEnableSwitchesIncludeAndRollsBack(t *testing.T) {
	s := newSecEnv(t)
	s.panelConf("tailnet_only.conf")
	confPath := filepath.Join(s.home, "sites", "panel.conf")
	orig, _ := os.ReadFile(confPath)
	ck, cs := s.login(t, "127.0.0.1", uaMac) // dari Mac mini sendiri (loopback): tidak bisa terkunci
	st := s.pa(t, ck)
	if st.Mode != "tailnet" || st.Exists {
		t.Fatalf("status awal: %+v", st)
	}
	for _, d := range st.Devices {
		if !d.Allowed {
			t.Errorf("sebelum aktif semua perangkat tailnet boleh: %+v", d)
		}
	}
	s.stepup(t, ck, cs, "127.0.0.1")
	post := func(body string) *httptest.ResponseRecorder {
		return s.do("POST", "/api/security/panel-access", body, ck, cs, "127.0.0.1", "")
	}
	if w := post(`{"ips":["100.64.0.30"],"sha":""}`); w.Code != 409 || !strings.Contains(w.Body.String(), "aktifkan dulu") {
		t.Fatalf("tanpa enable: %d %s", w.Code, w.Body)
	}
	os.WriteFile(filepath.Join(s.home, "fail_test"), nil, 0o644)
	if w := post(`{"ips":["100.64.0.30"],"sha":"","enable":true}`); w.Code != 422 {
		t.Fatalf("enable gagal: %d %s", w.Code, w.Body)
	}
	if b, _ := os.ReadFile(confPath); string(b) != string(orig) || s.snippet() != "" {
		t.Fatalf("rollback enable: conf=%s snippet=%q", b, s.snippet())
	}
	os.Remove(filepath.Join(s.home, "fail_test"))
	if w := post(`{"ips":["100.64.0.30"],"sha":"","enable":true}`); w.Code != 200 {
		t.Fatalf("enable: %d %s", w.Code, w.Body)
	}
	b, _ := os.ReadFile(confPath)
	if strings.Contains(string(b), "tailnet_only.conf") || strings.Count(string(b), "panel_devices.conf;") != 2 {
		t.Fatalf("panel.conf:\n%s", b)
	}
	if baks, _ := filepath.Glob(filepath.Join(s.app.NginxDir, "panel.conf.bak-*")); len(baks) == 0 {
		t.Fatalf("cadangan panel.conf: %v", baks)
	}
	if st := s.pa(t, ck); st.Mode != "devices" {
		t.Fatalf("mode setelah enable: %+v", st)
	}
	if !hasAudit(s.actions(), "panel_access_enable|1 perangkat: phone") {
		t.Fatalf("audit: %v", s.actions())
	}

	// Bentuk config tak dikenal: tidak ada yang diubah.
	os.WriteFile(confPath, []byte("server { listen 443; }\n"), 0o644)
	if w := post(`{"ips":["100.64.0.30"],"sha":"x","enable":true}`); w.Code != 409 || !strings.Contains(w.Body.String(), "tidak dikenali") {
		t.Fatalf("unknown: %d %s", w.Code, w.Body)
	}
}

func TestUAInfo(t *testing.T) {
	for ua, want := range map[string]string{uaMac: "Safari · macOS", uaLinux: "Chrome · Linux", uaIPhone: "Safari · iOS", "curl/8": "", "Mozilla/5.0 (Windows NT 10.0) Chrome/130 Safari/537 Edg/130": "Edge · Windows"} {
		if got := core.UADetail(ua); got != want {
			t.Errorf("%q -> %q, mau %q", ua, got, want)
		}
	}
	if b, o := core.ParseUADetail("password"); b != "" || o != "" {
		t.Error("detail lama harus kosong")
	}
}
