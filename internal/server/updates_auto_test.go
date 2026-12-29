package server_test

import (
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

func TestSameUpdateIsNotQueuedTwice(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	body := `{"target":"zz-slow","confirm":"zz-slow"}`
	c, b := o.Post("/api/updates/apply", body)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	id := testenv.JobID(t, b)
	if c, b := o.Post("/api/updates/apply", body); c != 409 || !strings.Contains(b, "err.updates.already_queued") {
		t.Fatalf("the same target while it is still running should return 409: %d %s", c, b)
	}
	c, b = o.Post("/api/updates/apply", `{"target":"gh","confirm":"gh"}`)
	if c != 202 {
		t.Fatalf("another target should be allowed to queue: %d %s", c, b)
	}
	other := testenv.JobID(t, b)
	o.WaitJob(id)
	o.WaitJob(other)
	if c, b := o.Post("/api/updates/apply", body); c != 202 {
		t.Fatalf("should be allowed again once it has finished: %d %s", c, b)
	} else {
		o.WaitJob(testenv.JobID(t, b))
	}
}

func TestUpdateListIsFreshAfterAnUpdateJob(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	_, b := o.Post("/api/updates/apply", `{"target":"zz-slow","confirm":"zz-slow"}`)
	id := testenv.JobID(t, b)
	o.GetJSON("/api/updates") // read while the job is running: must not survive the end of the job
	n := strings.Count(o.Calls(), "[update][check]")
	o.WaitJob(id)
	o.GetJSON("/api/updates")
	o.App.BG.Wait() // the page has its answer; the check runs behind it
	if strings.Count(o.Calls(), "[update][check]") != n+1 {
		t.Fatal("the old list still counts as new after the update finished")
	}
}

func TestNoBackupConsentIsExplicitAndScoped(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	for _, tg := range []string{"npm:9router", "mise:pnpm"} {
		if c, _ := o.Post("/api/updates/apply", `{"target":"`+tg+`","confirm":"`+tg+`","no_backup":true}`); c != 400 {
			t.Errorf("%s: %d", tg, c)
		}
	}
	_, b := o.Post("/api/updates/apply", `{"target":"gh","confirm":"gh"}`)
	o.WaitJob(testenv.JobID(t, b))
	if strings.Contains(o.Calls(), "--no-backup") {
		t.Fatal("--no-backup must not be sent without consent")
	}
	_, b = o.Post("/api/updates/apply", `{"target":"gh","confirm":"gh","no_backup":true}`)
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "[update][apply][gh][--no-backup]") {
		t.Fatalf("argv: %s", o.Calls())
	}
}

func TestAutoUpdateSettingsAreStrict(t *testing.T) {
	o := testenv.NewP3Env(t)
	good := `{"enabled":true,"mode":"install","every":"weekly","day":"sun","time":"04:00"}`
	if c, b := o.Post("/api/updates/auto", good); c != 403 || !strings.Contains(b, "kata sandi ulang") {
		t.Fatalf("without step-up: %d %s", c, b)
	}
	if c, _ := o.Post("/api/updates/auto/ack", `{}`); c != 403 {
		t.Fatalf("ack without step-up: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, bad := range []string{
		`{}`,
		`{"mode":"install","every":"weekly","day":"sun","time":"04:00"}`,
		`{"enabled":true,"mode":"all","every":"weekly","day":"sun","time":"04:00"}`,
		`{"enabled":true,"mode":"install","every":"hourly","day":"sun","time":"04:00"}`,
		`{"enabled":true,"mode":"install","every":"weekly","day":"0","time":"04:00"}`,
		`{"enabled":true,"mode":"install","every":"weekly","day":"sun","time":"24:00"}`,
		`{"enabled":true,"mode":"install","every":"weekly","day":"sun","time":"4:00"}`,
		`{"enabled":true,"mode":"install","every":"weekly","day":"sun","time":"04:00\n"}`,
		`{"enabled":true,"mode":"install","every":"weekly","day":"--json","time":"04:00"}`,
	} {
		if c, b := o.Post("/api/updates/auto", bad); c != 400 {
			t.Errorf("%s -> %d %s", bad, c, b)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab was called with bad input")
	}
	c, b := o.Post("/api/updates/auto", good)
	if c != 200 || !strings.Contains(b, `"state":"on"`) {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "[update][auto][on][--mode][install][--every][weekly][--day][sun][--time][04:00][--json]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	if _, a := o.GetJSON("/api/audit"); !strings.Contains(a, "update_auto") {
		t.Fatalf("audit: %s", a)
	}
}

func TestParseAutoDropsForeignValues(t *testing.T) {
	base := `"mode":"install","every":"weekly","day":"sun","time":"04:00","state":"on"`
	for _, bad := range []string{`x`, `{}`, `{"mode":"x","every":"weekly","day":"sun","time":"04:00","state":"on"}`, strings.Replace("{"+base+"}", `"on"`, `"hacked"`, 1)} {
		if _, err := updates.ParseAuto(bad); err == nil {
			t.Errorf("should be rejected: %s", bad)
		}
	}
	s, err := updates.ParseAuto("{" + base + `,"hold":{"at":1,"name":"<b>"},"last":{"id":1,"result":"ok","why":"evil","installed":[{"name":"gh","from":"1","to":"2"},{"name":"<script>","from":"1","to":"2"}],"skipped":[{"name":"Visual Studio","from":"1","to":"2","reason":"evil","names":["a;b","php"]},{"name":"x","from":"$(id)","to":"2"}]}}`)
	if err != nil {
		t.Fatal(err)
	}
	if s.Hold.Name != "" || s.Last.Why != "" || len(s.Last.Installed) != 1 || len(s.Last.Skipped) != 1 || s.Last.Skipped[0].Reason != "unknown" || strings.Join(s.Last.Skipped[0].Names, ",") != "php" {
		t.Fatalf("%+v %+v", s.Last, s.Hold)
	}
	if s, err := updates.ParseAuto("{" + base + `,"last":{"id":1,"result":"evil"}}`); err != nil || s.Last != nil {
		t.Fatalf("an unknown result should be dropped: %+v %v", s.Last, err)
	}
}

func TestOnlyPlainHomebrewToolsCanShowAsAutomatic(t *testing.T) {
	c, err := updates.ParseCheck(`{"items":[
{"kind":"tool","source":"homebrew","name":"gh","from":"1.0","to":"1.1","target":"gh","auto":true,"auto_reason":"safe"},
{"kind":"service","source":"homebrew","name":"nginx","from":"1.0","to":"1.1","target":"nginx","auto":true,"auto_reason":"safe"},
{"kind":"tool","source":"homebrew","name":"a","from":"1.0","to":"1.1","target":"a","auto":true,"auto_reason":"shared","auto_names":["php","x y"]},
{"kind":"tool","source":"homebrew","name":"b","from":"1.0","to":"1.1","target":"b","auto":true,"auto_reason":"safe","major":true},
{"kind":"tool","source":"homebrew","name":"php","from":"1.0","to":"1.1","target":"php","note":"blocked","blocked_libs":["krb5","$(id)"],"blocked_by":["postgresql@17"]}]}`)
	if err != nil || len(c.Items) != 5 {
		t.Fatalf("%+v %v", c, err)
	}
	for i, want := range []bool{true, false, false, false, false} {
		if c.Items[i].Auto != want {
			t.Errorf("%s auto=%v", c.Items[i].Name, c.Items[i].Auto)
		}
	}
	if c.Items[1].AutoReason != "unknown" || c.Items[2].AutoReason != "shared" || strings.Join(c.Items[2].AutoNames, ",") != "php" || strings.Join(c.Items[4].BlockedLibs, ",") != "krb5" {
		t.Fatalf("%+v", c.Items)
	}
}

func TestFailedJobsCarryOneLineReason(t *testing.T) {
	for out, want := range map[string]string{
		"baris\nlab: netdata tidak terpasang lewat Homebrew\n\n":                              "lab: netdata tidak terpasang lewat Homebrew",
		"OK: a\nSEBAGIAN BERHASIL. Perlu perhatian:\n  - belum naik: gh\n  - lain\n":          "belum naik: gh",
		"Error: No such keg\nselesai\n":                                                       "Error: No such keg",
		"\x1b[31mGAGAL: tidak ada paket yang naik. Cek: brew doctor\x1b[0m\nekor yang lain\n": "GAGAL: tidak ada paket yang naik. Cek: brew doctor",
		"boom\n": "boom",
		"\n \n":  "",
	} {
		if got := store.FailReason(out); got != want {
			t.Errorf("%q -> %q, want %q", out, got, want)
		}
	}
	o := testenv.NewP3Env(t)
	now := o.App.Now()
	o.App.Store.AddJob("u", "update_apply php", "gagal", "rahasia di log\nlab: x di-pin", 1, now)
	o.App.Store.AddJob("u", "update_apply gh", "ok", "lab: bukan alasan", 0, now)
	_, b := o.GetJSON("/api/jobs")
	if !strings.Contains(b, `"reason":"lab: x di-pin"`) || strings.Contains(b, "bukan alasan") || strings.Contains(b, "rahasia di log") {
		t.Fatalf("job list: %s", b)
	}
}

func writeAuto(t *testing.T, home, body string) {
	t.Helper()
	d := filepath.Join(home, ".config/macminiops")
	if err := os.MkdirAll(d, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(d, "auto-update-state.json"), []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestAutoUpdateSendsOneSummaryPerRun(t *testing.T) {
	n, _, _, _, env := setupNotify(t, "bad")
	o := env.(interface{ GetJSON(string) (int, string) })
	app := testenv.AppOf(env)
	now := app.Now()
	overview.AutoUpdateTick(app, now)
	if n.f.n() != 0 {
		t.Fatal("there should be no message without a status file")
	}
	run := func(id, result, extra string, push string) string {
		return `{"last":{"id":` + id + `,"at":5,"ended":` + strconv.FormatInt(now.Unix(), 10) + `,"result":"` + result + `","push":` + push + extra + `}`
	}
	writeAuto(t, app.Home, run("1", "ok", `,"installed":[{"name":"gh","from":"1.0","to":"1.1"}],"skipped":[{"name":"php","from":"1","to":"2","reason":"runtime"}]`, "true")+`}`)
	n.f.setCode(500)
	overview.AutoUpdateTick(app, now)
	n.f.setCode(200)
	for i := 0; i < 5; i++ {
		overview.AutoUpdateTick(app, now.Add(time.Duration(i)*time.Minute))
	}
	if n.f.n() != 2 { // one failed to send, one succeeded
		t.Fatalf("one run = one message (tried again when sending fails): %d", n.f.n())
	}
	if m := n.f.last(); !strings.Contains(m.Body, "gh 1.1") || !strings.Contains(m.Body, "1 pembaruan menunggu") {
		t.Fatalf("%+v", m)
	}
	writeAuto(t, app.Home, run("2", "ok", "", "false")+`}`)
	overview.AutoUpdateTick(app, now)
	if n.f.n() != 2 {
		t.Fatal("nothing new: there should be no message")
	}
	writeAuto(t, app.Home, run("3", "failed", `,"failed":{"name":"gh","from":"1.0","to":"1.1","why":"partial"}`, "true")+`,"hold":{"at":5,"name":"gh"}}`)
	overview.AutoUpdateTick(app, now)
	overview.AutoUpdateTick(app, now)
	if n.f.n() != 3 || n.f.last().Priority != "high" {
		t.Fatalf("failed: there should be one important message: %d %+v", n.f.n(), n.f.last())
	}
	_, a := o.GetJSON("/api/audit?q=update_auto_run")
	if strings.Count(a, `"action":"update_auto_run"`) != 3 {
		t.Fatalf("every run should be recorded exactly once: %s", a)
	}
}
