package menubar_test

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/menubar"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func summary(t *testing.T, a *core.App, lang string) (menubar.Summary, string) {
	t.Helper()
	w := httptest.NewRecorder()
	menubar.Handler(a).ServeHTTP(w, httptest.NewRequest("GET", "/v1/summary?lang="+lang, nil))
	if w.Code != 200 {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	var s menubar.Summary
	if err := json.Unmarshal(w.Body.Bytes(), &s); err != nil {
		t.Fatal(err)
	}
	return s, w.Body.String()
}

const downServices = `case "$1 $2" in
"service list") printf '[{"id":"mariadb","label":"MariaDB","group":"Database","kind":"launchd","state":"stopped","installed":true,"ctl":true}]';;
*) echo "ok";; esac`

func TestNothingIsClaimedBeforeItIsKnown(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	calls := o.Calls()
	s, body := summary(t, o.App, "id")
	if s.Known || s.Checked != 0 || len(s.Alerts) != 0 || s.Update.Known || s.Mem != nil || s.API != menubar.API {
		t.Errorf("%s", body)
	}
	for _, want := range []string{`"alerts":[]`, `"mem":null`} {
		if !strings.Contains(body, want) {
			t.Errorf("%s is missing in %s", want, body)
		}
	}
	for _, x := range s.Sites {
		if x.State != "unknown" {
			t.Errorf("%s was never checked: %s", x.Name, x.State)
		}
	}
	if len(s.Sites) != 2 || s.Sites[0].Name != "api" || s.Sites[1].Name != "demo" {
		t.Errorf("the sites of the user, without those of the panel itself: %+v", s.Sites)
	}
	if strings.Contains(strings.TrimPrefix(o.Calls(), calls), "service") {
		t.Error("the app must not start a check of its own")
	}
}

func TestTheAlertsAreThoseOfThePanelInTheSentencesOfThePhone(t *testing.T) {
	o := testenv.NewOpsEnv(t, downServices)
	list, _ := overview.CurrentAlerts(o.App)
	id, _ := summary(t, o.App, "id")
	en, _ := summary(t, o.App, "en")
	if !id.Known || id.Checked != o.Now().Unix() || len(id.Alerts) != len(list) || len(en.Alerts) != len(list) || len(list) == 0 {
		t.Fatalf("%+v\n%+v", list, id)
	}
	find := func(s menubar.Summary, id string) menubar.Alert {
		for _, x := range s.Alerts {
			if x.ID == id {
				return x
			}
		}
		t.Fatalf("%s is missing in %+v", id, s.Alerts)
		return menubar.Alert{}
	}
	a, b := find(id, "svc-mariadb"), find(en, "svc-mariadb")
	if a.Title != "MariaDB tidak berjalan" || a.Over != "MacPanel pulih: MariaDB tidak berjalan" || a.Level != "bad" || a.Link != "#/aplikasi" {
		t.Errorf("%+v", a)
	}
	if b.Title != "MariaDB is not running" || b.Over != "MacPanel recovered: MariaDB is not running" || en.Over == id.Over {
		t.Errorf("%+v", b)
	}
	o.Advance(6 * time.Minute)
	if s, _ := summary(t, o.App, "id"); s.Known || len(s.Alerts) == 0 {
		t.Errorf("alerts of 6 minutes ago say nothing about now: %+v", s)
	}
}

func TestBackupIsNoneOnlyWhenThatIsKnown(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	if s, _ := summary(t, o.App, "id"); s.Backup.State != "none" {
		t.Errorf("%+v", s.Backup)
	}
	d := filepath.Join(o.App.Root, "backup/staging/20261229-023000")
	os.MkdirAll(d, 0o755)
	at := time.Unix(1_799_990_000, 0)
	os.Chtimes(d, at, at)
	o.Advance(time.Minute)
	if s, _ := summary(t, o.App, "id"); s.Backup.State != "ok" || s.Backup.At != at.Unix() {
		t.Errorf("%+v", s.Backup)
	}
}

func TestNoSecretLeavesThroughTheSocket(t *testing.T) {
	o := testenv.NewOpsEnv(t, downServices)
	o.Stepup()
	const topic = "topik-rahasia-panjang-12345"
	if c, b := o.Post("/api/notify", `{"topic":"`+topic+`","enabled":true}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	os.WriteFile(filepath.Join(o.Home, "Developer/proj/.env"), []byte("DB_PASSWORD=sangatrahasia\n"), 0o600)
	// The reason of a failed offsite copy is the output of another program.
	cfg := filepath.Join(o.Home, ".config/macminiops")
	os.MkdirAll(cfg, 0o700)
	os.MkdirAll(filepath.Join(o.App.Root, "backup/staging/20261229-023000"), 0o755)
	os.WriteFile(filepath.Join(cfg, "backup-dest.conf"), []byte("OFFSITE_DIR=/Volumes/zz-tidak-ada/mm\n"), 0o600)
	os.WriteFile(filepath.Join(cfg, "offsite-last.json"), []byte(`{"ok":false,"dir":"/Volumes/zz-tidak-ada/mm","at":900,"error":"rsync `+o.Home+`/kunci password=sangatrahasia"}`), 0o600)
	overview.CurrentAlerts(o.App)
	_, body := summary(t, o.App, "id")
	if !strings.Contains(body, "rsync ~/kunci password= [disamarkan]") {
		t.Errorf("the reason itself has to arrive: %s", body)
	}
	for _, bad := range []string{topic, "sangatrahasia", o.Home, "ntfy", ".env"} {
		if strings.Contains(body, bad) {
			t.Errorf("%q is in %s", bad, body)
		}
	}
}

func TestTheSocketHasOnePathAndOnlyReads(t *testing.T) {
	h := menubar.Handler(testenv.NewAppsEnv(t).App)
	for _, c := range []struct {
		method, target string
		want           int
	}{
		{"GET", "/v1/summary?lang=en", 200}, {"POST", "/v1/summary?lang=en", 405}, {"DELETE", "/v1/summary?lang=en", 405}, {"GET", "/v1/summary", 400},
		{"GET", "/v1/summary?lang=en&site=toko", 400}, {"GET", "/", 404}, {"GET", "/api/alerts", 404}, {"GET", "/v1/summary/../../healthz", 307}, {"POST", "/api/services/nginx/stop", 404},
	} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest(c.method, c.target, nil))
		if w.Code != c.want {
			t.Errorf("%s %s: %d, want %d", c.method, c.target, w.Code, c.want)
		}
	}
}
