package server_test

import (
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const (
	loginCopy  = "demo-feature-login-baru-12" // of feature/Login_Baru#12, at 4f1c2ab
	ongkirCopy = "demo-fix-ongkir"            // of fix/ongkir, its last update failed
)

// pusher sends signed pushes for demo, whose webhook deploys main, and gives what they started.
type pusher struct {
	t     *testing.T
	o     hookEnv
	sec   string
	n     int
	event string
	repo  string
}

type hookEnv interface {
	Hook(site, body, sig, event, delivery, ip string) *httptest.ResponseRecorder
	Calls() string
	Advance(time.Duration)
}

func (p *pusher) body(branch, commit string, deleted bool) string {
	b, _ := json.Marshal(map[string]any{"ref": branch, "after": commit, "deleted": deleted, "n": p.n, "repository": map[string]any{"full_name": p.repo}})
	return string(b)
}

func (p *pusher) send(ref, commit string, deleted bool) (int, string) {
	p.t.Helper()
	p.n++
	body := p.body(ref, commit, deleted)
	w := p.o.Hook("demo", body, testenv.Sign(p.sec, body), p.event, fmt.Sprint(p.n), "1.1.1.1")
	return w.Code, w.Body.String()
}

// ran: the commands since the last look, without what they got on stdin.
func ranSince(o hookEnv, before string) string {
	return strings.ReplaceAll(argvOnly(strings.TrimPrefix(o.Calls(), before)), "CALL:", "")
}

func TestAPushReachesTheSiteAndItsCopiesByBranch(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	p := &pusher{t: t, o: o, sec: testenv.SetupHook(t, o), event: "push", repo: "tim/toko"}
	record := testenv.PreviewRecord
	for _, c := range []struct{ name, ref, want, answer string }{
		{"the branch of the site", "refs/heads/main", "[deploy][run][demo][git_pull,composer_install]", `"job"`},
		{"the branch of a copy", "refs/heads/feature/Login_Baru#12", "[preview][update][" + loginCopy + "]", loginCopy},
		{"the branch of a copy that failed before", "refs/heads/fix/ongkir", "[preview][update][" + ongkirCopy + "]", ongkirCopy},
		{"a branch without a copy", "refs/heads/feature/keranjang", "", `"ignored":"branch"`},
		{"a new branch that looks like a copy", "refs/heads/feature/Login_Baru#13", "", `"ignored":"branch"`},
		{"a tag with the name of a copied branch", "refs/tags/fix/ongkir", "", `"ignored":"branch"`},
		{"a ref with only the name", "fix/ongkir", "", `"ignored":"branch"`},
	} {
		o.Advance(time.Hour)
		before := o.Calls()
		code, answer := p.send(c.ref, "abcdef1234", false)
		o.App.BG.Wait()
		if got := strings.TrimSpace(ranSince(o, before)); code != 202 || got != c.want || !strings.Contains(answer, c.answer) {
			t.Errorf("%s: %d %s ran %q, want %q", c.name, code, answer, got, c.want)
		}
	}
	// One branch for both: the site and the copy are brought up to date.
	o.SetCopies(strings.Replace(record, `"branch":"fix/ongkir"`, `"branch":"main"`, 1))
	o.Advance(time.Hour)
	before := o.Calls()
	p.send("refs/heads/main", "bbbbbbb", false)
	o.App.BG.Wait()
	if got := ranSince(o, before); !strings.Contains(got, "[deploy][run][demo]") || !strings.Contains(got, "[preview][update]["+ongkirCopy+"]") {
		t.Errorf("main of the site and of a copy: %s", got)
	}
	if strings.Contains(o.Calls(), "[create]") {
		t.Fatalf("a push made a copy: %s", o.Calls())
	}
}

func TestPullRequestsAndOtherRepositoriesNeverReachACopy(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	p := &pusher{t: t, o: o, sec: testenv.SetupHook(t, o), event: "push", repo: "Tim/Toko"}
	before := o.Calls()
	for _, event := range []string{"pull_request", "pull_request_target", "pull_request_review", "create", "fork", "workflow_run", "issue_comment", ""} {
		p.event = event
		if code, b := p.send("refs/heads/fix/ongkir", "abcdef1", false); code != 202 || !strings.Contains(b, `"ignored":"event"`) {
			t.Errorf("event %q: %d %s", event, code, b)
		}
	}
	p.event = "push"
	for _, repo := range []string{"penyerang/toko", "tim/toko-lain", "toko", ""} {
		p.repo = repo
		if _, b := p.send("refs/heads/fix/ongkir", "abcdef1", false); !strings.Contains(b, `"ignored"`) {
			t.Errorf("push from %q: %s", repo, b)
		}
		if _, b := o.GetJSON("/api/sites/demo/previews"); !strings.Contains(b, `"other_repo":"`+repo) || strings.Contains(b, `"other_repo":""`) {
			t.Errorf("the page does not say that %q was refused: %s", repo, b)
		}
	}
	o.App.BG.Wait()
	if got := ranSince(o, before); strings.Contains(got, "[update]") || strings.Contains(got, "[create]") || strings.Contains(got, "[deploy]") {
		t.Fatalf("something ran: %s", got)
	}
	// The right repository clears the note. An unreadable remote counts as another repository.
	p.repo = "Tim/Toko"
	p.send("refs/heads/fix/ongkir", "abcdef1", false)
	o.App.BG.Wait()
	if _, b := o.GetJSON("/api/sites/demo/previews"); !strings.Contains(b, `"other_repo":""`) {
		t.Errorf("the note stays: %s", b)
	}
	o.Advance(time.Hour)
	if err := os.RemoveAll(filepath.Join(o.App.Wwwroot, ongkirCopy, ".git")); err != nil {
		t.Fatal(err)
	}
	if _, b := p.send("refs/heads/fix/ongkir", "abcdef2", false); !strings.Contains(b, `"ignored"`) {
		t.Errorf("a copy without a remote: %s", b)
	}
}

func TestADeletedBranchIsMarkedAndItsCopyStays(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	p := &pusher{t: t, o: o, sec: testenv.SetupHook(t, o), event: "push", repo: "Tim/Toko"}
	gone := func() bool {
		var d struct {
			Copies []struct {
				Name string
				Gone bool
			}
		}
		_, b := o.GetJSON("/api/sites/demo/previews")
		if json.Unmarshal([]byte(b), &d) != nil || len(d.Copies) != 2 {
			t.Fatalf("previews: %s", b)
		}
		for _, c := range d.Copies {
			if c.Name == loginCopy {
				return c.Gone
			}
		}
		return false
	}
	before := o.Calls()
	if _, b := p.send("refs/heads/feature/Login_Baru#12", "0000000", true); !strings.Contains(b, `"ignored":"branch"`) {
		t.Error(b)
	}
	o.App.BG.Wait()
	if !gone() {
		t.Error("the page does not say that the branch is gone")
	}
	if got := ranSince(o, before); strings.Contains(got, "[update]") || strings.Contains(got, "[remove]") {
		t.Errorf("deleting a branch ran something: %s", got)
	}
	p.send("refs/heads/feature/Login_Baru#12", "abcdef1", false)
	o.App.BG.Wait()
	if gone() {
		t.Error("the branch is back, and it still counts as gone")
	}
}

// The webhook of the site can be off for the site and still serve its copies. Without copies, or with automatic updates off, a webhook that is off answers nobody.
func TestTheWebhookServesCopiesOnlyWhileTheyAreUpdatedAutomatically(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	p := &pusher{t: t, o: o, sec: testenv.SetupHook(t, o), event: "push", repo: "Tim/Toko"}
	try := func(ref string) (int, string) {
		o.Advance(time.Hour)
		before := o.Calls()
		code, _ := p.send(ref, "abcdef1", false)
		o.App.BG.Wait()
		return code, ranSince(o, before)
	}
	if c, b := o.Post("/api/sites/demo/hook", `{"enabled":false,"branch":"main","steps":["git_pull"]}`); c != 200 {
		t.Fatal(c, b)
	}
	if code, ran := try("refs/heads/fix/ongkir"); code != 202 || !strings.Contains(ran, "[preview][update]["+ongkirCopy+"]") {
		t.Errorf("deploys off, copies on: %d %s", code, ran)
	}
	if code, ran := try("refs/heads/main"); code != 202 || ran != "" {
		t.Errorf("deploys are off: %d %s", code, ran)
	}
	o.SetCopies(strings.Replace(testenv.PreviewRecord, `"auto":true`, `"auto":false`, 1))
	if code, ran := try("refs/heads/fix/ongkir"); code != 404 || ran != "" {
		t.Errorf("both off: %d %s", code, ran)
	}
	o.SetCopies("")
	if code, ran := try("refs/heads/fix/ongkir"); code != 404 || ran != "" {
		t.Errorf("no copies: %d %s", code, ran)
	}
	o.SetCopies("{rusak")
	if code, ran := try("refs/heads/fix/ongkir"); code != 404 || ran != "" {
		t.Errorf("a record that cannot be read: %d %s", code, ran)
	}
}

// A copy has no webhook of its own, also when a site with that name left one behind.
func TestTheAddressOfACopyIsNoWebhook(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	sec := testenv.SetupHook(t, o)
	if _, err := o.App.Store.DB.Exec("INSERT INTO hooks(site,secret_enc,branch,steps,enabled) SELECT '" + loginCopy + "',secret_enc,'main','git_pull',1 FROM hooks WHERE site='demo'"); err != nil {
		t.Fatal(err)
	}
	body := `{"ref":"refs/heads/main","after":"abcdef1","repository":{"full_name":"Tim/Toko"}}`
	before := o.Calls()
	if w := o.Hook(loginCopy, body, testenv.Sign(sec, body), "push", "x", "1.1.1.1"); w.Code != 404 {
		t.Errorf("%d %s", w.Code, w.Body)
	}
	o.App.BG.Wait()
	if got := ranSince(o, before); got != "" {
		t.Errorf("ran %s", got)
	}
}

// Every copy has its own turn with one follow-up, and what changed while a push waited counts.
func TestPushesToACopyWaitForItsOwnTurn(t *testing.T) {
	old := deploy.HookWait
	t.Cleanup(func() { deploy.HookWait = old })
	waits, release := make(chan time.Duration, 10), make(chan struct{})
	deploy.HookWait = func(d time.Duration) { waits <- d; <-release }

	o := testenv.NewPreviewEnv(t)
	p := &pusher{t: t, o: o, sec: testenv.SetupHook(t, o), event: "push", repo: "Tim/Toko"}
	runs := func(name string) int { return strings.Count(o.Calls(), "CALL:[preview][update]["+name+"]") }

	o.App.Mu.Lock() // another job holds the turn
	if _, b := p.send("refs/heads/fix/ongkir", "aaaaaa1", false); !strings.Contains(b, `"job"`) {
		t.Fatalf("the first push should become a job: %s", b)
	}
	for _, c := range []string{"aaaaaa2", "aaaaaa3"} {
		if _, b := p.send("refs/heads/fix/ongkir", c, false); !strings.Contains(b, `"queued"`) {
			t.Fatalf("a push while busy should be remembered: %s", b)
		}
	}
	if _, b := p.send("refs/heads/feature/Login_Baru#12", "bbbbbb1", false); !strings.Contains(b, `"job"`) {
		t.Errorf("another copy should not wait for this one: %s", b)
	}
	o.App.Mu.Unlock()
	if d := <-waits; d != deploy.HookMinGap {
		t.Errorf("gap %v", d)
	}
	close(release)
	o.App.BG.Wait()
	if runs(ongkirCopy) != 2 || runs(loginCopy) != 1 {
		t.Fatalf("three pushes while busy are one follow-up: %d, and %d for the other copy", runs(ongkirCopy), runs(loginCopy))
	}
	if j := o.Do("GET", "/api/jobs", "", o.Cookie, "", nil).Body.String(); !strings.Contains(j, "webhook_preview "+ongkirCopy+" aaaaaa3") || strings.Contains(j, "aaaaaa2") {
		t.Errorf("the follow-up should carry the newest commit: %s", j)
	}

	// Within the gap, and removed while it waited.
	release = make(chan struct{})
	if _, b := p.send("refs/heads/fix/ongkir", "aaaaaa4", false); !strings.Contains(b, `"queued"`) {
		t.Fatalf("a push within the gap: %s", b)
	}
	<-waits
	o.SetCopies(strings.Replace(testenv.PreviewRecord, `"state":"failed"`, `"state":"removing"`, 1))
	close(release)
	o.App.BG.Wait()
	if runs(ongkirCopy) != 2 {
		t.Error("a copy that is being removed was updated")
	}
}

func TestAPushThatIsAlreadyThereOrPausedRunsNothing(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	p := &pusher{t: t, o: o, sec: testenv.SetupHook(t, o), event: "push", repo: "Tim/Toko"}
	before := o.Calls()
	if _, b := p.send("refs/heads/feature/Login_Baru#12", "4f1c2ab9999999999999999999999999999999ff", false); !strings.Contains(b, `"ignored"`) {
		t.Errorf("the copy has this commit already: %s", b)
	}
	conf := o.App.SiteFile(ongkirCopy)
	if err := os.Rename(conf, conf+".disabled"); err != nil {
		t.Fatal(err)
	}
	if _, b := p.send("refs/heads/fix/ongkir", "abcdef1", false); !strings.Contains(b, "dijeda") {
		t.Errorf("a paused copy: %s", b)
	}
	o.App.BG.Wait()
	if got := ranSince(o, before); got != "" {
		t.Errorf("ran %s", got)
	}
	// The same commit after a failed update is a second try.
	if err := os.Rename(conf+".disabled", conf); err != nil {
		t.Fatal(err)
	}
	p.send("refs/heads/fix/ongkir", "90be1d7", false)
	o.App.BG.Wait()
	if got := ranSince(o, before); !strings.Contains(got, "[preview][update]["+ongkirCopy+"]") {
		t.Errorf("no second try: %q", got)
	}
}

// The panel stopped in the middle of an update: it goes on after the start.
func TestAnUnfinishedPushToACopyIsResumed(t *testing.T) {
	old := deploy.HookWait
	t.Cleanup(func() { deploy.HookWait = old })
	deploy.HookWait = func(time.Duration) {}
	o := testenv.NewPreviewEnv(t)
	testenv.SetupHook(t, o)
	push := fmt.Sprintf(`{"Branch":"fix/ongkir","Commit":"abcdef1","IP":"1.1.1.1","At":%d}`, o.Now().Unix()-60)
	if err := o.App.Store.SetSetting("hook_pending:"+ongkirCopy, push); err != nil {
		t.Fatal(err)
	}
	deploy.HookHandler(o.App)
	o.App.BG.Wait()
	if n := strings.Count(o.Calls(), "CALL:[preview][update]["+ongkirCopy+"]"); n != 1 {
		t.Errorf("%d runs: %s", n, o.Calls())
	}
}

type changeable interface {
	SetCopies(record string)
	Post(path, body string) (int, string)
}

// What was true when the push arrived may have changed when it is its turn.
func TestAWaitingPushLooksAgainBeforeItRuns(t *testing.T) {
	old := deploy.HookWait
	t.Cleanup(func() { deploy.HookWait = old })
	rec := testenv.PreviewRecord
	for name, c := range map[string]struct {
		change func(o changeable)
		runs   int
	}{
		"nothing changed":     {func(changeable) {}, 2},
		"updates turned off":  {func(o changeable) { o.SetCopies(strings.Replace(rec, `"auto":true`, `"auto":false`, 1)) }, 1},
		"another branch":      {func(o changeable) { o.SetCopies(strings.Replace(rec, `"branch":"fix/ongkir"`, `"branch":"lain"`, 1)) }, 1},
		"the copy is gone":    {func(o changeable) { o.SetCopies("") }, 1},
		"the webhook is gone": {func(o changeable) { o.Post("/api/sites/demo/hook/remove", `{}`) }, 1},
		"updated by hand since": {func(o changeable) {
			o.SetCopies(strings.Replace(rec, `"state":"failed","commit":"90be1d7"`, `"state":"ok","commit":"aaaaaa2"`, 1))
		}, 1},
	} {
		waits, release := make(chan struct{}, 4), make(chan struct{})
		deploy.HookWait = func(time.Duration) { waits <- struct{}{}; <-release }
		o := testenv.NewPreviewEnv(t)
		p := &pusher{t: t, o: o, sec: testenv.SetupHook(t, o), event: "push", repo: "Tim/Toko"}
		p.send("refs/heads/fix/ongkir", "aaaaaa1", false)
		p.send("refs/heads/fix/ongkir", "aaaaaa2ffffffffffffffffffffffffffffffffff", false)
		<-waits
		c.change(o)
		close(release)
		o.App.BG.Wait()
		if n := strings.Count(o.Calls(), "CALL:[preview][update]["+ongkirCopy+"]"); n != c.runs {
			t.Errorf("%s: %d runs, want %d", name, n, c.runs)
		}
	}
}
