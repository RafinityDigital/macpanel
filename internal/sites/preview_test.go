package sites

import (
	"context"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// Checking a copy every minute would keep it awake, and its failures are part of trying something out.
func TestTestCopiesAreNotChecked(t *testing.T) {
	w := newWorld(t, "toko", "toko-a")
	w.Root = w.root
	w.file("server/preview/preview.json", `{"copies":{"toko-a":{"parent":"toko","branch":"a","state":"ok"}}}`)
	uptimeTick(context.Background(), w.App, w.docker)
	if n := w.asked.Load(); n != 1 {
		t.Errorf("%d sites were asked, want only toko", n)
	}
	if u := uptimeOf(w.App); u.sites["toko"] == nil || u.sites["toko-a"] != nil {
		t.Errorf("%+v", u.sites)
	}
	for _, r := range siteRows(w.App) {
		if r.Name == "toko-a" && (r.Copy == nil || r.Failing(true)) {
			t.Errorf("%+v", r)
		}
	}
}

func TestBranchNames(t *testing.T) {
	for _, b := range []string{"main", "feature/Login_Baru#12", "日本語", "a@b", "v1.2", "a'b", "a$(id)"} {
		if !branchOK(b) {
			t.Errorf("%q is a branch that Git allows", b)
		}
	}
	for _, b := range []string{"", "@", "-x", "--all", "a b", "a..b", "a//b", "/a", "a/", ".a", "a/.b", "a.lock", "a.lock/b", "a.", "a~1", "a^", "a:b", "a?", "a*", "a[b", `a\b`, "a@{1}", "a\nb", "a\x00", "a\u202eb", "a\u00a0b", "\xff", strings.Repeat("a", 201)} {
		if branchOK(b) {
			t.Errorf("%q was accepted", b)
		}
	}
}

// The list of routes keeps operators and tokens out; the handler does not depend on it.
func TestOutgoingConnectionsAreForAnAdminInTheBrowser(t *testing.T) {
	w := newWorld(t, "toko", "toko-a")
	w.Root = w.root
	w.file("server/preview/preview.json", `{"copies":{"toko-a":{"parent":"toko","branch":"a","state":"ok"}}}`)
	for _, ss := range []store.Session{{Role: store.RoleOperator}, {Role: store.RoleViewer}, {Role: "admin", Via: "token"}} {
		r := httptest.NewRequest("POST", "/api/sites/toko-a/preview/net", strings.NewReader(`{"for":"off"}`))
		r.Header.Set("Content-Type", "application/json")
		r.SetPathValue("name", "toko-a")
		rec := httptest.NewRecorder()
		func() {
			defer func() { // past the check it needs a real panel
				if recover() != nil {
					t.Errorf("%s %s went on", ss.Role, ss.Via)
				}
			}()
			PreviewNet(w.App, rec, r, &ss)
		}()
		if rec.Code != 403 {
			t.Errorf("%s %s: %d %s", ss.Role, ss.Via, rec.Code, rec.Body)
		}
	}
}

// The dialog shows the address before the copy exists. The same table is in cli/tests/test_previewrec.py, whose command picks the name.
func TestTheAddressOfANewCopy(t *testing.T) {
	for _, c := range []struct{ site, branch, taken, want string }{
		{"toko", "feature/Login_Baru#12", "", "toko-feature-login-baru-12"},
		{"toko", "feature-login", "toko-feature-login", "toko-feature-login-7080"},
		{"toko", "日本語", "", "toko-469f"},
		{"toko-kue-ibu-sari-bandung", "feature/login", "", "toko-kue-ibu-s-feature-lo-626b"},
	} {
		if n := copyAddress(c.site, c.branch, func(n string) bool { return n == c.taken }); n != c.want || !newSiteRE.MatchString(n) {
			t.Errorf("%s %s: %q, want %q", c.site, c.branch, n, c.want)
		}
	}
}
