package server_test

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/menubar"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func menubarStatus(t *testing.T, body string) menubar.Status {
	t.Helper()
	var s menubar.Status
	if err := json.Unmarshal([]byte(body), &s); err != nil {
		t.Fatal(err)
	}
	return s
}

func putApp(t *testing.T, home, id string) {
	t.Helper()
	d := filepath.Join(home, "Applications/MacPanel.app/Contents")
	os.MkdirAll(d, 0o755)
	os.WriteFile(filepath.Join(d, "Info.plist"), []byte("<plist><dict><key>CFBundleIdentifier</key>\n<string>"+id+"</string><key>MacPanelVersion</key><string>v1.10.0</string></dict></plist>"), 0o644)
}

func TestMenubarStateOfferAndRoles(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	c, b := o.GetJSON("/api/menubar")
	if s := menubarStatus(t, b); c != 200 || s.State != "none" || !s.Offer || s.Here {
		t.Fatalf("%d %s", c, b)
	}
	if c, b := o.Post("/api/menubar/offer", `{}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if _, b := o.GetJSON("/api/menubar"); menubarStatus(t, b).Offer {
		t.Error("the offer was closed: it does not come back")
	}

	putApp(t, o.Home, "com.macminiops.menubar")
	if _, b := o.GetJSON("/api/menubar"); menubarStatus(t, b).State != "off" || menubarStatus(t, b).Version != "v1.10.0" {
		t.Errorf("installed, but it has not asked for anything: %s", b)
	}
	r := httptest.NewRequest("GET", "/v1/summary?lang=id", nil)
	menubar.Handler(o.App).ServeHTTP(httptest.NewRecorder(), r) // `macpanel status`
	if _, b := o.GetJSON("/api/menubar"); menubarStatus(t, b).State != "off" {
		t.Errorf("another reader is not the app: %s", b)
	}
	r.Header.Set("User-Agent", "MacPanel-menubar")
	menubar.Handler(o.App).ServeHTTP(httptest.NewRecorder(), r)
	if _, b := o.GetJSON("/api/menubar"); menubarStatus(t, b).State != "on" {
		t.Errorf("the app has just asked: %s", b)
	}
	app := filepath.Join(o.Home, "Applications/MacPanel.app")
	os.Rename(app, app+".moved")
	os.Symlink(app+".moved", app)
	if _, b := o.GetJSON("/api/menubar"); menubarStatus(t, b).State != "foreign" {
		t.Errorf("a link is not ours, as in cli/labcli/menubar.py: %s", b)
	}
	os.Remove(app)
	putApp(t, o.Home, "com.example.other")
	if _, b := o.GetJSON("/api/menubar"); menubarStatus(t, b).State != "foreign" || menubarStatus(t, b).Offer {
		t.Errorf("a program of somebody else with that name: %s", b)
	}

	o.Stepup()
	tok, _ := o.MkToken("full")
	if c, _ := o.Bearer("GET", "/api/menubar", "", tok); c != 403 {
		t.Errorf("a token: %d", c)
	}
	if !o.App.Store.SetRole("admin", "viewer") {
		t.Fatal("role")
	}
	cookie, csrf, _ := o.Login(o.Code(1))
	if w := o.Do("GET", "/api/menubar", "", cookie, csrf, nil); w.Code != 403 {
		t.Errorf("a viewer: %d %s", w.Code, w.Body)
	}
	if w := o.Do("POST", "/api/apps/menubar/install", "{}", cookie, csrf, nil); w.Code != 403 {
		t.Errorf("a viewer installs: %d %s", w.Code, w.Body)
	}
}

// The session layer refuses them already; the handler does not count on that.
func TestMenubarOfferIsOnlyClosedByAnAdmin(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	for role, want := range map[string]int{"viewer": 403, "operator": 403, "admin": 200} {
		w := httptest.NewRecorder()
		r := httptest.NewRequest("POST", "/api/menubar/offer", strings.NewReader("{}"))
		r.Header.Set("Content-Type", "application/json")
		menubar.CloseOffer(o.App, w, r, &store.Session{User: "x", Role: role, Stage: "full"})
		if w.Code != want {
			t.Errorf("%s: %d %s, want %d", role, w.Code, w.Body, want)
		}
	}
}

func TestMenubarOfferIsNotMadeTwice(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	d := filepath.Join(o.Home, ".config/macminiops")
	os.MkdirAll(d, 0o700)
	os.WriteFile(filepath.Join(d, "menubar-offered"), nil, 0o600) // removed in the terminal, or declined during the installation
	if _, b := o.GetJSON("/api/menubar"); menubarStatus(t, b).Offer {
		t.Error("it was installed, removed or declined before")
	}
}

func TestMenubarIsInstalledAndRemovedLikeAnOptionalApp(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	if c, _ := o.Post("/api/apps/menubar/install", `{}`); c != 403 {
		t.Errorf("without verifying again: %d", c)
	}
	o.Stepup()
	c, b := o.Post("/api/apps/menubar/install", `{}`)
	if c != 202 && c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if c, _ := o.Post("/api/apps/menubar/remove", `{"confirm":"x"}`); c != 400 {
		t.Errorf("without typing the name: %d", c)
	}
	c, b = o.Post("/api/apps/menubar/remove", `{"confirm":"menubar"}`)
	if c != 202 && c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if got := o.Calls(); !strings.Contains(got, "[app][install][menubar]") || !strings.Contains(got, "[app][remove][menubar]") {
		t.Errorf("%s", got)
	}
}
