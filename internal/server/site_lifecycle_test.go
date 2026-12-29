package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// restarted: a new panel app on top of the same database, key and folders, as after a panel restart (panel deploy, reboot, crash).
func restarted(a *core.App) *core.App {
	b := server.NewApp(a.Store, a.Key, a.Cfg)
	b.Now, b.LabBin, b.Home, b.Root, b.Wwwroot, b.SitesDir, b.ApacheDir = a.Now, a.LabBin, a.Home, a.Root, a.Wwwroot, a.SitesDir, a.ApacheDir
	b.NginxDir, b.CertDir, b.LogDir, b.ErrLog = a.NginxDir, a.CertDir, a.LogDir, a.ErrLog
	b.Timeout, b.LongTimeout, b.ProbeAddr = a.Timeout, a.LongTimeout, ""
	a.Store.MarkStaleJobs(a.Now())
	return b
}

func pushBody(n int) string {
	return fmt.Sprintf(`{"ref":"refs/heads/main","after":"%07x"}`, n)
}

func instantHookWait(t *testing.T) *[]time.Duration {
	old := deploy.HookWait
	t.Cleanup(func() { deploy.HookWait = old })
	var waits []time.Duration
	deploy.HookWait = func(d time.Duration) { waits = append(waits, d) }
	return &waits
}

// A push in progress or still waiting when the panel went down used to vanish without a trace: the site stayed on the old commit until the next push.
func TestWebhookPushSurvivesPanelRestart(t *testing.T) {
	waits := instantHookWait(t)
	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	sec := testenv.SetupHook(t, o)
	runs := func() int { return strings.Count(o.Calls(), "CALL:[deploy][run][demo]") }

	o.App.Mu.Lock() // another job holds the turn; the panel goes down before the deploy gets to run (this lock is never released)
	for n := 1; n <= 2; n++ {
		if w := o.Hook("demo", pushBody(n), testenv.Sign(sec, pushBody(n)), "push", fmt.Sprintf("r%d", n), "1.1.1.1"); w.Code != 202 {
			t.Fatalf("push %d: %d %s", n, w.Code, w.Body.String())
		}
	}
	if runs() != 0 {
		t.Fatal("the deploy should not have run yet")
	}

	b := restarted(o.App)
	deploy.HookHandler(b) // called once when `panel serve` starts
	b.BG.Wait()
	if runs() != 1 {
		t.Fatalf("the pending push should run exactly once after the panel is back up, got %d", runs())
	}
	if len(*waits) == 0 || (*waits)[0] != deploy.HookMinGap {
		t.Errorf("the follow-up deploy should wait for the gap first (the old process may still be shutting down): %v", *waits)
	}
	if j := o.Do("GET", "/api/jobs", "", o.Cookie, "", nil).Body.String(); !strings.Contains(j, "0000002") {
		t.Errorf("the follow-up should carry the newest commit: %s", j)
	}

	// What is already done is not repeated at the next restart.
	c := restarted(b)
	deploy.HookHandler(c)
	c.BG.Wait()
	if runs() != 1 {
		t.Fatalf("a push that was already done ran again: %d", runs())
	}
}

// A deploy that itself brings the panel down must not repeat forever, and a stale push or a webhook that is turned off does not run.
func TestWebhookResumeIsBounded(t *testing.T) {
	instantHookWait(t)
	for name, tc := range map[string]struct {
		between func(o siteEnv, a *core.App)
		later   time.Duration
		want    int
	}{
		"webhook turned off": {func(o siteEnv, a *core.App) {
			h := a.Store.GetHook("demo")
			h.Enabled = false
			a.Store.PutHook(h)
		}, time.Minute, 0},
		"webhook deleted": {func(o siteEnv, a *core.App) { a.Store.DeleteHook("demo") }, time.Minute, 0},
		"branch changed": {func(o siteEnv, a *core.App) {
			h := a.Store.GetHook("demo")
			h.Branch = "rilis"
			a.Store.PutHook(h)
		}, time.Minute, 0},
		"off for more than a day": {nil, 25 * time.Hour, 0},
		"off for a moment":        {nil, time.Hour, 1},
	} {
		t.Run(name, func(t *testing.T) {
			o := testenv.NewOpsEnv(t, "")
			sec := testenv.SetupHook(t, o)
			o.App.Mu.Lock()
			o.Hook("demo", pushBody(7), testenv.Sign(sec, pushBody(7)), "push", "b-"+name, "1.1.1.1")
			if tc.between != nil {
				tc.between(o, o.App)
			}
			b := restarted(o.App)
			now := o.Now().Add(tc.later)
			b.Now = func() time.Time { return now }
			deploy.HookHandler(b)
			b.BG.Wait()
			if n := strings.Count(o.Calls(), "CALL:[deploy][run][demo]"); n != tc.want {
				t.Errorf("%d deploys, should be %d", n, tc.want)
			}
		})
	}
	// The panel goes down again and again while the same deploy runs: tried again at most twice.
	o := testenv.NewOpsEnv(t, "")
	sec := testenv.SetupHook(t, o)
	o.App.Mu.Lock()
	o.Hook("demo", pushBody(8), testenv.Sign(sec, pushBody(8)), "push", "loop", "1.1.1.1")
	a := o.App
	jobs := func() (n int) {
		o.App.Store.DB.QueryRow("SELECT count(*) FROM jobs WHERE action LIKE 'webhook_deploy %'").Scan(&n)
		return n
	}
	for i := 0; i < 5; i++ {
		a = restarted(a)
		a.Mu.Lock() // goes down again before it finishes
		deploy.HookHandler(a)
		time.Sleep(50 * time.Millisecond)
	}
	if n := jobs(); n != 3 {
		t.Errorf("the job ran %d times (should be 1 original + 2 retries)", n)
	}
}

// The webhook of a site that is no longer served: its signature is still valid, but every push used to create a failed job.
func TestPushToPausedSiteIsAcknowledgedWithoutAJob(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	sec := testenv.SetupHook(t, o)
	f := o.App.SiteFile("demo")
	os.Rename(f, f+".disabled")
	w := o.Hook("demo", pushBody(3), testenv.Sign(sec, pushBody(3)), "push", "p1", "1.1.1.1")
	o.App.BG.Wait()
	if w.Code != 202 || !strings.Contains(w.Body.String(), "ignored") || strings.Contains(o.Calls(), "[deploy]") {
		t.Fatalf("%d %s", w.Code, w.Body.String())
	}
	os.Rename(f+".disabled", f)
	if w := o.Hook("demo", pushBody(3), testenv.Sign(sec, pushBody(3)), "push", "p1", "1.1.1.1"); !strings.Contains(w.Body.String(), "job") {
		t.Errorf("the same delivery should run once the site is active again: %s", w.Body.String())
	}
	o.App.BG.Wait()
}

// The steps that `macpanel deploy info` offers must be accepted by the panel. go_build, pip_install and app_restart used to be rejected with "unknown step": deploys
// of Go, Python and Next.js projects from the panel (manual or webhook) could never apply new code.
func TestEveryStepTheCLIOffersIsAccepted(t *testing.T) {
	src, err := os.ReadFile("../../cli/labcli/deploy.py")
	if err != nil {
		t.Fatal(err)
	}
	_, body, _ := strings.Cut(string(src), "def available(")
	body, _, _ = strings.Cut(body, "\n\n\n")
	ids := map[string]bool{}
	for _, m := range regexp.MustCompile(`\("([a-z_]+)", f?"`).FindAllStringSubmatch(body, -1) {
		ids[m[1]] = true
	}
	if len(ids) < 13 || !ids["go_build"] || !ids["git_pull"] {
		t.Fatalf("the step list of the CLI cannot be read: %v", ids)
	}
	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	o.Stepup()
	for id := range ids {
		if c, b := o.Post("/api/sites/demo/deploy", `{"steps":["`+id+`"]}`); c != 202 {
			t.Errorf("deploy %s: %d %s", id, c, b)
		}
		if c, b := o.Post("/api/sites/demo/hook", `{"enabled":true,"branch":"main","steps":["`+id+`"]}`); c != 200 {
			t.Errorf("webhook %s: %d %s", id, c, b)
		}
	}
	o.App.BG.Wait()
}

// Removing a site = nothing is left in the panel. Its webhook used to stay alive: a new site with the same name inherited the old secret and steps.
func TestRemovingASiteForgetsItsWebhook(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	testenv.SetupHook(t, o)
	enc := o.App.Store.GetHook("demo").SecretEnc
	auth := func(name string) error {
		_, err := os.Stat(sites.AuthFile(o.App, name))
		return err
	}
	o.Post("/api/sites/demo/auth/users", `{"user":"tim","password":"kata-sandi-1"}`)
	o.Post("/api/sites", `{"name":"demo","target":"3000"}`) // refused by lab: the name is still in use
	if o.App.Store.GetHook("demo") == nil || auth("demo") != nil {
		t.Fatal("a site that still exists must not lose its webhook or its users")
	}
	conf := o.App.SiteFile("demo")
	b, _ := os.ReadFile(conf)
	os.Remove(conf) // what `macpanel site remove` does
	if c, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if o.App.Store.GetHook("demo") != nil || auth("demo") == nil {
		t.Error("the webhook or the basic auth users were left behind after the site was removed")
	}
	os.WriteFile(conf, b, 0o644)
	// Removed in the terminal (the panel does not know), then created again in the panel with the same name.
	for path, body := range map[string]string{
		"/api/sites":            `{"name":"toko","target":"3000"}`,
		"/api/installer":        `{"kind":"laravel","name":"toko"}`,
		"/api/sites/demo/clone": `{"dst":"toko"}`,
	} {
		o.App.Store.PutHook(&store.Hook{Site: "toko", SecretEnc: enc, Branch: "main", Steps: []string{"git_pull"}, Enabled: true})
		os.WriteFile(sites.AuthFile(o.App, "toko"), []byte("tim:x\n"), 0o600)
		if c, b := o.Post(path, body); c != 200 && c != 202 {
			t.Fatalf("%s: %d %s", path, c, b)
		}
		if o.App.Store.GetHook("toko") != nil || auth("toko") == nil {
			t.Errorf("%s: the new site inherited the webhook or the users of the old site", path)
		}
	}
	o.App.BG.Wait()
}

// Names the panel protects (e.g. hello) used to be accepted by the installer and by cloning: the site was made, but the panel refused to manage or delete it.
func TestInstallerAndCloneRefuseNamesThePanelCannotManage(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	o.Stepup()
	for name := range core.ProtectedSites {
		for path, body := range map[string]string{
			"/api/installer":        `{"kind":"laravel","name":"` + name + `"}`,
			"/api/sites/demo/clone": `{"dst":"` + name + `"}`,
			"/api/sites":            `{"name":"` + name + `","target":"3000"}`,
		} {
			if c, b := o.Post(path, body); c != 400 {
				t.Errorf("%s %s: %d %s", path, name, c, b)
			}
		}
	}
	if strings.Contains(o.Calls(), "[appinstall]") || strings.Contains(o.Calls(), "[siteclone]") {
		t.Error("lab must not be called for a rejected name")
	}
}

// It must still be possible to close the public access of a paused or vanished site from the panel.
func TestPublicAccessOfAPausedSiteCanBeClosed(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	f := o.App.SiteFile("demo")
	os.Rename(f, f+".disabled")
	if c, b := o.Post("/api/sites/demo/public/off", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[public][off][demo]") {
		t.Fatalf("%d %s", c, b)
	}
	if c, _ := o.Post("/api/sites/..%2Fx/public/off", `{}`); c != 400 && c != 404 {
		t.Errorf("bad name: %d", c)
	}
}

// A commit message like "change password: x" is caught by the secret masking of the panel. The closing quote of the JSON used to be swallowed as well, so the
// Deploy tab failed to open. The CLI now writes it as \u003a (public.py dump; tested in cli/tests/test_installer_matrix.py); this makes sure that the panel
// reads it whole.
func TestDeployInfoSurvivesSecretLookingCommitMessages(t *testing.T) {
	line := `{"site": "demo", "dir": "/x", "php": "8.4", "steps": [], "git": {"branch": "main", "commit": "abc1234 perbaiki reset password\u003a x", "dirty": false, "remote": true}}`
	o := testenv.NewOpsEnv(t, "printf '%s\\n' '"+strings.ReplaceAll(line, `\`, `\`)+"'")
	c, b := o.GetJSON("/api/sites/demo/deploy")
	var d struct{ Git struct{ Commit string } }
	json.Unmarshal([]byte(b), &d)
	if c != 200 || d.Git.Commit != "abc1234 perbaiki reset password: x" {
		t.Fatalf("%d %s", c, b)
	}
}

// Saving can wait its turn behind a long action (changing the domain suffix, cloning). What happens in the meantime must not be overwritten: a site that had
// just been paused used to become active again (and have two configs), and a domain suffix that had just been changed went back to the old one.
func TestSavingWhileWaitingDoesNotUndoWhatHappenedMeanwhile(t *testing.T) {
	for _, act := range []string{"dijeda", "diubah", "dihapus"} {
		for _, via := range []string{"editor", "formulir", "versi"} {
			t.Run(act+"/"+via, func(t *testing.T) {
				o := testenv.NewSiteEnv(t)
				o.Stepup()
				putSite(t, o, o.Home, "statis")
				a := testenv.AppOf(o)
				f := a.SiteFile("toko")
				old := o.SiteConf("toko")
				a.Store.AddVersion("toko", "admin", old, "awal", a.Now())
				id := a.Store.Versions("toko")[0].ID
				save := map[string]func() (int, string){
					"editor":   func() (int, string) { return o.RawEdit("toko", old+"# baru\n") },
					"formulir": func() (int, string) { return saveModel(o, "toko", siteSettings(t, o, "toko").Model, false) },
					"versi":    func() (int, string) { return o.Post("/api/sites/toko/restore", fmt.Sprintf(`{"id":%d}`, id)) },
				}[via]
				a.Mu.Lock() // a long action is running
				type reply struct {
					code int
					body string
				}
				got := make(chan reply, 1)
				go func() { c, b := save(); got <- reply{c, b} }()
				time.Sleep(400 * time.Millisecond)
				want := ""
				switch act {
				case "dijeda":
					os.Rename(f, f+".disabled")
				case "dihapus":
					os.Remove(f)
				case "diubah":
					want = strings.ReplaceAll(old, "toko.lab", "toko.test")
					os.WriteFile(f, []byte(want), 0o644)
				}
				a.Mu.Unlock()
				r := <-got
				if now := o.SiteConf("toko"); now != want {
					t.Errorf("the config was overwritten (%d %s):\n%s", r.code, r.body, now)
				}
				if r.code == 200 || !strings.Contains(r.body, "muat ulang") {
					t.Errorf("response: %d %s", r.code, r.body)
				}
			})
		}
	}
}
