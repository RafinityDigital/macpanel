package server_test

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// `macpanel setup check` exits 1 when a required part is failing; the list must still reach the screen.
const fakeSetup = `case "$1 $2" in
"setup check") printf '{"ok":false,"checks":[{"id":"https","level":"must","ok":false,"what":"%s","next":"macpanel nginx test","why":"mati"},{"id":"php","level":"todo","ok":true,"what":"PHP","next":"","why":""},{"id":"x","level":"aneh","ok":true}]}' "$5"; exit 1;;
"setup plan") if [ "$3" = mise ]; then echo "macpanel: rusak" >&2; exit 1; fi; printf '{"target":"%s","download":1600000,"blocks":[]}' "$3";;
"runtime list") exec sh "$HOME/runtime.sh";;
*) echo "OK: $1 $2";;
esac`

type checkBody struct {
	Checks []struct {
		ID, What, Why, Next string
		OK                  bool
	}
	Checked int64
	Hidden  bool
}

func getCheck(t *testing.T, get func(string) (int, string), q string) checkBody {
	t.Helper()
	c, b := get("/api/setup/check" + q)
	var r checkBody
	if c != 200 || json.Unmarshal([]byte(b), &r) != nil {
		t.Fatalf("GET /api/setup/check%s: %d %s", q, c, b)
	}
	return r
}

func TestSetupCheckShowsFailuresAndIsReusedForAMinute(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeSetup)
	runs := func() int { return strings.Count(o.Calls(), "[setup][check]") }
	r := getCheck(t, o.GetJSON, "")
	if len(r.Checks) != 2 || r.Checks[0].ID != "https" || r.Checks[0].OK || r.Checks[0].Why != "mati" || r.Checks[0].What != "id" || r.Hidden {
		t.Fatalf("failing checks must come through and unknown levels are dropped: %+v", r)
	}
	getCheck(t, o.GetJSON, "")
	if runs() != 1 {
		t.Fatalf("a result from the last minute is reused, but lab ran %d times", runs())
	}
	if e := getCheck(t, o.GetJSON, "?lang=en"); e.Checks[0].What != "en" || runs() != 2 {
		t.Fatalf("another language has its own result: %+v", e)
	}
	getCheck(t, o.GetJSON, "?lang=xx%20--yes")
	if runs() != 2 {
		t.Fatal("an unknown language must fall back to the default")
	}
	getCheck(t, o.GetJSON, "?fresh=1")
	if runs() != 3 {
		t.Fatal("Check again must really check")
	}
	o.Advance(61 * time.Second)
	getCheck(t, o.GetJSON, "")
	if runs() != 4 {
		t.Fatal("a result older than a minute must be read again")
	}
	o.App.MutGen.Add(1)
	getCheck(t, o.GetJSON, "")
	if runs() != 5 {
		t.Fatal("after a change the old result must not be used")
	}
}

func TestSetupCheckThatCannotBeReadIsAnError(t *testing.T) {
	for _, fake := range []string{`echo "Traceback" >&2; exit 1`, `printf '{"checks":[]}'`, `printf '{"checks":[{"id":"a","level":"must"}]}'; exit 2`} {
		o := testenv.NewOpsEnv(t, fake)
		if c, b := o.GetJSON("/api/setup/check"); c != 502 || !strings.Contains(b, "err.setup.could_not_check_install") {
			t.Errorf("%s: %d %s", fake, c, b)
		}
	}
}

func TestStartCardStaysClosedForThePanel(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeSetup)
	if c, b := o.Post("/api/setup/card", `{"hidden":true}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !getCheck(t, o.GetJSON, "").Hidden {
		t.Fatal("a closed card came back")
	}
	cookie, _, _ := o.Login(o.Code(1)) // another device
	other := func(p string) (int, string) {
		w := o.Do("GET", p, "", cookie, "", nil)
		return w.Code, w.Body.String()
	}
	if !getCheck(t, other, "").Hidden {
		t.Fatal("closed on one device must be closed on all of them")
	}
	o.Post("/api/setup/card", `{"hidden":false}`)
	if getCheck(t, other, "").Hidden {
		t.Fatal("it can be shown again")
	}
	if c, b := o.GetJSON("/api/audit"); c != 200 || strings.Count(b, `"setup_card"`) != 2 {
		t.Fatalf("closing and showing must be in the audit log: %s", b)
	}
}

// A Mac where everything was done once must not see "Start here" again just because something is off; the Installation health page still says so.
func TestStartCardIsOverOnceEverythingWasDone(t *testing.T) {
	const fake = `if [ -f "$HOME/putus" ]; then ok=false; else ok=true; fi
printf '{"checks":[{"id":"https","level":"must","ok":true},{"id":"tailscale","level":"todo","ok":%s},{"id":"redis","level":"opt","ok":false}]}' $ok`
	o := testenv.NewOpsEnv(t, fake)
	flag := filepath.Join(o.Home, "putus")
	os.WriteFile(flag, nil, 0o600)
	if getCheck(t, o.GetJSON, "?card=1").Hidden {
		t.Fatal("something is still open, the card must show")
	}
	os.Remove(flag)
	o.Advance(61 * time.Second)
	if !getCheck(t, o.GetJSON, "?card=1").Hidden {
		t.Fatal("everything is done (optional parts do not count): the card is over")
	}
	os.WriteFile(flag, nil, 0o600)
	o.Advance(61 * time.Second)
	before := strings.Count(o.Calls(), "[setup][check]")
	if r := getCheck(t, o.GetJSON, "?card=1"); !r.Hidden || len(r.Checks) != 0 {
		t.Fatalf("Tailscale turned off afterwards brought the card back: %+v", r)
	}
	if strings.Count(o.Calls(), "[setup][check]") != before {
		t.Fatal("a closed card must not run lab on every visit to the Overview")
	}
	if r := getCheck(t, o.GetJSON, ""); len(r.Checks) != 3 || r.Checks[1].OK {
		t.Fatalf("the Installation health page still lists it: %+v", r)
	}
	o.Post("/api/setup/card", `{"hidden":false}`)
	if getCheck(t, o.GetJSON, "?card=1").Hidden {
		t.Fatal("it can be shown again while something is still open")
	}
}

func TestInstallingAPartNeedsThePasswordAndRunsInTheBackground(t *testing.T) {
	for _, c := range []struct{ path, body, args, job string }{
		{"/api/db/mariadb/install", `{"lang":"en"}`, "[setup][db][mariadb][--lang][en]", "db_install MariaDB"},
		{"/api/db/pgsql/install", `{}`, "[setup][db][pgsql][--lang][id]", "db_install PostgreSQL"},
		{"/api/setup/redis/install", `{"lang":"--yes"}`, "[setup][redis][--lang][id]", "setup_install Redis"},
		{"/api/setup/mise/install", `{"lang":"en"}`, "[setup][mise][--lang][en]", "setup_install mise"},
	} {
		o := testenv.NewOpsEnv(t, fakeSetup)
		if code, b := o.Post(c.path, c.body); code != 403 || !strings.Contains(b, "err.core.need_password") && !strings.Contains(b, "verifikasi") {
			t.Fatalf("%s without the password: %d %s", c.path, code, b)
		}
		o.Stepup()
		code, b := o.Post(c.path, c.body)
		var r struct{ Job int64 }
		json.Unmarshal([]byte(b), &r)
		if code != 202 || r.Job == 0 {
			t.Fatalf("%s: %d %s", c.path, code, b)
		}
		o.App.BG.Wait()
		if !strings.Contains(o.Calls(), c.args) || strings.Count(o.Calls(), "CALL:") != 1 {
			t.Fatalf("%s: %s", c.path, o.Calls())
		}
		if _, b := o.GetJSON("/api/jobs"); !strings.Contains(b, c.job) {
			t.Fatalf("%s is not in the history: %s", c.job, b)
		}
	}
}

// From the route down to Homebrew with the real `lab`, not a stand-in: only brew and curl are fake, in a temporary Homebrew prefix.
func TestMiseIsInstalledThroughTheRealLab(t *testing.T) {
	probe := exec.Command("/usr/bin/env", "python3", "-c", "import sys; sys.exit(sys.version_info < (3, 12))")
	probe.Env = []string{"PATH=/opt/homebrew/bin:/usr/bin:/bin"} // the PATH the panel gives lab
	if probe.Run() != nil {
		t.Skip("lab needs a newer Python than the one on this machine")
	}
	lab, err := filepath.Abs("../../cli/macpanel")
	if err != nil {
		t.Fatal(err)
	}
	o := testenv.NewOpsEnv(t, `export MACPANEL_BREW_PREFIX="$HOME/brew"; exec python3 '`+lab+`' "$@"`)
	bin := filepath.Join(o.Home, "brew/bin")
	os.MkdirAll(bin, 0o755)
	for name, body := range map[string]string{
		"curl": `printf 401`,
		"brew": `case "$*" in
"install --dry-run mise") printf '==> Would install 1 formula:\nmise  2026.1.0  (18.3MB)\n';;
"info mise") printf '==> mise: stable 2026.1.0 (bottled)\nInstalled Size: 52.7MB\n';;
"install mise") echo "==> Fetching mise"; mkdir -p "$HOME/brew/opt/mise"; touch "$HOME/brew/bin/mise";;
*) echo "unexpected: $*" >&2; exit 9;;
esac`,
	} {
		os.WriteFile(filepath.Join(bin, name), []byte("#!/bin/sh\n"+body+"\n"), 0o755)
	}
	plan := func() (p struct {
		Ready, Online  bool
		Download, Disk int64
		Blocks         []struct{ Code string }
	}) {
		c, b := o.GetJSON("/api/setup/plan/mise?lang=en")
		if c != 200 || json.Unmarshal([]byte(b), &p) != nil {
			t.Fatalf("plan: %d %s", c, b)
		}
		return
	}
	if p := plan(); p.Ready || !p.Online || p.Download != 18_300_000 || p.Disk != 71_000_000 || len(p.Blocks) != 0 {
		t.Fatalf("before installing: %+v", p)
	}
	o.Stepup()
	c, b := o.Post("/api/setup/mise/install", `{"lang":"en"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	j := o.WaitJob(testenv.JobID(t, b))
	if j.Status != "ok" || !strings.Contains(j.Output, "[1/1] downloading and installing mise\n  ==> Fetching mise\nOK: mise is installed.") {
		t.Fatalf("%+v", j)
	}
	if !plan().Ready {
		t.Fatal("the plan does not see that mise is installed now")
	}
}

func TestOnlyKnownPartsReachLab(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeSetup)
	o.Stepup()
	for path, want := range map[string]int{"/api/db/redis/install": 400, "/api/setup/nginx/install": 404, "/api/setup/mariadb/install": 404, "/api/setup/--yes/install": 404} {
		if c, b := o.Post(path, `{}`); c != want {
			t.Errorf("%s: %d %s", path, c, b)
		}
	}
	if c, _ := o.GetJSON("/api/setup/plan/nginx"); c != 404 {
		t.Errorf("a plan for an unknown part: %d", c)
	}
	if o.Calls() != "" {
		t.Fatalf("lab was called: %s", o.Calls())
	}
	if c, b := o.GetJSON("/api/setup/plan/redis?lang=en"); c != 200 || !strings.Contains(b, `"download":1600000`) || !strings.Contains(o.Calls(), "[setup][plan][redis][--json][--lang][en]") {
		t.Fatalf("plan: %d %s %s", c, b, o.Calls())
	}
	if c, b := o.GetJSON("/api/setup/plan/mise"); c != 502 || !strings.Contains(b, "err.setup.could_not_read_plan") {
		t.Fatalf("a plan that cannot be read: %d %s", c, b)
	}
}

func TestRuntimesWithoutMiseOfferTheInstallInsteadOfAnError(t *testing.T) {
	o := testenv.NewOpsEnv(t, `if [ "$1 $2" = "runtime list" ]; then echo "macpanel: mise belum terpasang; pasang di halaman Runtime, atau jalankan macpanel setup mise" >&2; exit 4; fi`)
	if c, b := o.GetJSON("/api/runtime"); c != 200 || !strings.Contains(b, `"missing":true`) || !strings.Contains(b, `"runtimes":[]`) {
		t.Fatalf("%d %s", c, b)
	}
	o = testenv.NewOpsEnv(t, `printf 'node  24.1.0  ~/.config/mise/config.toml 24\n'`)
	if _, b := o.GetJSON("/api/runtime"); !strings.Contains(b, `"missing":false`) || !strings.Contains(b, "24.1.0") {
		t.Fatal(b)
	}
	for out, want := range map[string]string{`echo "macpanel: folder terkunci" >&2; exit 1`: "folder terkunci", `echo "Traceback" >&2; echo x; exit 1`: "gagal membaca daftar runtime"} {
		if c, b := testenv.NewOpsEnv(t, out).GetJSON("/api/runtime"); c != 502 || !strings.Contains(b, want) {
			t.Errorf("%s: %d %s", out, c, b)
		}
	}
}
