package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

type auditPage struct {
	Rows []struct {
		ID           int64
		User, Action string
		Detail, IP   string
	}
	Next  int64
	Total int
}

// signIns: every action about signing in, written down here as well on purpose.
var signIns = []string{"login_ok", "login_ok_no2fa", "login_trusted", "login_pwd_ok", "login_fail", "totp_fail", "login_locked", "totp_locked", "logout", "trust_add"}

// readers of the Activity page: what each asks with. siti is a read-only account; the tokens below full belong to the admin.
func readers(t *testing.T, o interface {
	MkToken(scope string) (string, int64)
	Bearer(method, path, body, tok string) (int, string)
	As(cookie, csrf, method, path, body string) (int, string)
	GetJSON(path string) (int, string)
}, viewer string) map[string]func(path string) (int, string) {
	t.Helper()
	by := func(scope string) func(string) (int, string) {
		tok, _ := o.MkToken(scope)
		return func(p string) (int, string) { return o.Bearer("GET", p, "", tok) }
	}
	return map[string]func(string) (int, string){
		"siti":    func(p string) (int, string) { return o.As(viewer, "", "GET", p, "") },
		"read":    by("read"),
		"operate": by("operate"),
		"full":    by("full"),
		"admin":   o.GetJSON,
	}
}

// Who signs in, and when and from where, is not for a read-only account, except about itself. What else happened is.
func TestTheActivityPageShowsSignInsOnlyToWhoMaySeeThem(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	st := o.App.Store
	st.CreateAccount("siti", "x", []byte("x"), store.RoleViewer, 1)
	viewer, _ := signedIn(t, o.App, "siti", o.Now())
	read := readers(t, o, viewer)
	if _, err := st.DB.Exec("DELETE FROM audit"); err != nil {
		t.Fatal(err)
	}
	for i := range 12 {
		for _, act := range signIns {
			for _, who := range []string{"admin", "siti", "salah-ketik", "Sandi-Rahasia-1"} {
				st.Audit(who, act, "Safari · macOS", "203.0.113."+fmt.Sprint(i), o.Now())
			}
		}
		st.Audit("token", "token_fail", "", "203.0.113.200", o.Now())
		st.Audit("admin", "site_settings", fmt.Sprint("demo -> ok ", i), "100.64.0.20", o.Now())
		st.Audit("admin", "stepup_ok", "", "100.64.0.20", o.Now())
	}
	const rest = 12 * 2 // what is not about signing in
	own, all := 12*len(signIns), 12*(4*len(signIns)+1)
	for _, x := range []struct {
		who, sees string
		total     int
	}{{"siti", "siti", rest + own}, {"read", "admin", rest + own}, {"operate", "admin", rest + own}, {"full", "", rest + all}, {"admin", "", rest + all}} {
		for _, limit := range []int{7, 200} {
			seen, cursor := 0, int64(0)
			for range 500 {
				page := fmt.Sprintf("/api/audit?limit=%d", limit)
				if cursor != 0 {
					page += fmt.Sprintf("&cursor=%d", cursor)
				}
				c, b := read[x.who](page)
				var pg auditPage
				if c != 200 || json.Unmarshal([]byte(b), &pg) != nil {
					t.Fatal(x.who, c, b)
				}
				if pg.Total != x.total {
					t.Fatalf("%s: total %d, want %d", x.who, pg.Total, x.total)
				}
				if pg.Next != 0 && len(pg.Rows) != limit {
					t.Errorf("%s: a page of %d instead of %d", x.who, len(pg.Rows), limit)
				}
				for _, r := range pg.Rows {
					if about := r.Action == "token_fail" || slices.Contains(signIns, r.Action); x.sees != "" && about && (r.User != x.sees || r.Action == "token_fail") {
						t.Fatalf("%s sees %+v", x.who, r)
					}
				}
				seen += len(pg.Rows)
				if cursor = pg.Next; cursor == 0 {
					break
				}
			}
			if seen != x.total {
				t.Errorf("%s, %d at a time: %d rows, want %d", x.who, limit, seen, x.total)
			}
		}
		// Searching does not find them either, and does not say how many there are.
		for q, hidden := range map[string]bool{"salah-ketik": true, "Sandi-Rahasia": true, "token_fail": true, "203.0.113.200": true, "site_settings": false} {
			_, b := read[x.who]("/api/audit?q=" + q)
			var pg auditPage
			if json.Unmarshal([]byte(b), &pg) != nil || (pg.Total == 0) != (hidden && x.sees != "") || (len(pg.Rows) == 0) != (pg.Total == 0) {
				t.Errorf("%s looks for %s: %s", x.who, q, b)
			}
		}
	}
	// Somebody can be called "token"; a refused token is still not theirs.
	if pg, err := st.AuditPageFor("token", store.PageReq{}); err != nil || pg.Total != rest {
		t.Errorf("%+v %v", pg, err)
	}
	// Nobody in particular: nothing about signing in.
	if pg, err := st.AuditPageFor("", store.PageReq{}); err != nil || pg.Total != rest {
		t.Errorf("%+v %v", pg, err)
	}
}

// A new action about signing in has to be in the list of the store, or a read-only account would see it.
func TestEveryActionAboutSigningInIsKnown(t *testing.T) {
	known := append(slices.Clone(signIns), "token_fail")
	other := []string{"login_new_ack"} // says only that somebody recognized a device
	found := 0
	for _, dir := range []string{"auth", "core", "store"} {
		files, _ := filepath.Glob(filepath.Join("..", dir, "*.go"))
		for _, f := range files {
			b, err := os.ReadFile(f)
			if err != nil {
				t.Fatal(err)
			}
			if strings.HasSuffix(f, "_test.go") {
				continue
			}
			for _, m := range regexp.MustCompile(`"((?:login|totp|token)_(?:[a-z0-9]+_)*(?:ok|no2fa|trusted|fail|locked|ack)|logout|trust_add)"`).FindAllStringSubmatch(string(b), -1) {
				found++
				if !slices.Contains(known, m[1]) && !slices.Contains(other, m[1]) {
					t.Errorf("%s: %s is not in the lists of internal/store/security.go", f, m[1])
				}
			}
		}
	}
	if found < len(known) {
		t.Errorf("found only %d", found)
	}
}

func TestAlertsAboutSignInsAreForWhoeverTheyAreAbout(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	st := o.App.Store
	st.CreateAccount("siti", "x", []byte("x"), store.RoleViewer, 1)
	viewer, _ := signedIn(t, o.App, "siti", o.Now())
	read := readers(t, o, viewer)
	device := func(who, ip string) {
		t.Helper()
		st.NoteLogin(who, "100.64.0.20", "", o.Now().Add(-time.Hour))
		if !st.NoteLogin(who, ip, "Safari · macOS", o.Now()) {
			t.Fatal("no new device for", who)
		}
	}
	fail := func(who, ip string, n int) {
		for range n {
			st.Audit(who, "login_fail", "", ip, o.Now())
		}
	}
	type alert struct {
		ID, Detail string
		Since      int64
	}
	check := func(when, path string, want map[string][]string) { // what each reader may see of these addresses
		t.Helper()
		for who, ask := range read {
			c, b := ask(path)
			if c != 200 {
				t.Fatal(who, c, b)
			}
			for _, ip := range []string{"203.0.113.1", "203.0.113.2", "203.0.113.3", "203.0.113.4"} {
				if got, may := strings.Contains(b, ip), slices.Contains(want[who], ip); got != may {
					t.Errorf("%s, %s, %s: sees %s %v, want %v\n%s", when, path, who, ip, got, may, b)
				}
			}
			for _, name := range []string{"salah-ketik"} {
				if may := who == "admin" || who == "full"; !may && strings.Contains(b, name) {
					t.Errorf("%s, %s, %s: sees the name %s", when, path, who, name)
				}
			}
		}
	}
	fresh := func() { o.Advance(overview.AlertsTTL + time.Second) }

	device("admin", "203.0.113.1")
	device("siti", "203.0.113.2")
	fail("siti", "203.0.113.3", 2)
	fail("salah-ketik", "203.0.113.4", 6)
	fresh()
	everything := []string{"203.0.113.1", "203.0.113.2", "203.0.113.4"}
	want := map[string][]string{"siti": {"203.0.113.2"}, "read": {"203.0.113.1"}, "operate": {"203.0.113.1"}, "full": everything, "admin": everything}
	check("others fail", "/api/alerts", want)
	check("others fail", "/api/alerts/history", want)

	// Enough failures of the account itself are its own business, with its own number.
	fail("siti", "203.0.113.3", 4)
	fail("salah-ketik", "203.0.113.4", 3)
	fresh()
	want["siti"] = []string{"203.0.113.2", "203.0.113.3"}
	check("its own fail", "/api/alerts", want)
	_, b := read["siti"]("/api/alerts")
	var d struct{ Alerts []alert }
	if json.Unmarshal([]byte(b), &d) != nil {
		t.Fatal(b)
	}
	i := slices.IndexFunc(d.Alerts, func(x alert) bool { return x.ID == "login-fail" })
	if i < 0 || !strings.HasPrefix(d.Alerts[i].Detail, "6 percobaan gagal") || d.Alerts[i].Since == 0 {
		t.Errorf("%+v", d.Alerts)
	}

	// Alerts about other things are for all of them.
	ids := func(who string) []string {
		_, b := read[who]("/api/alerts")
		var d struct{ Alerts []alert }
		_ = json.Unmarshal([]byte(b), &d)
		out := []string{}
		for _, x := range d.Alerts {
			if !strings.HasPrefix(x.ID, "login-") {
				out = append(out, x.ID)
			}
		}
		return out
	}
	if all := ids("admin"); len(all) == 0 || !slices.Equal(all, ids("siti")) || !slices.Equal(all, ids("read")) {
		t.Errorf("%v %v", ids("admin"), ids("siti"))
	}

	// Over, and in the history: the same.
	if _, err := st.DB.Exec("UPDATE login_new SET ack=1"); err != nil {
		t.Fatal(err)
	}
	o.Advance(16 * time.Minute)
	check("over", "/api/alerts", map[string][]string{})
	want["siti"] = []string{"203.0.113.2"}
	check("over", "/api/alerts/history", want)
}
