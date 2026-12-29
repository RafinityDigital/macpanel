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

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestPreviewsShowsTheCopiesOfASite(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	code, b := o.GetJSON("/api/sites/demo/previews")
	for _, want := range []string{`"limits":{"site":5,"mac":10,"free_gb":10,"remind_days":14}`, `"auto":true`, `"steps":["composer_install","artisan_migrate"]`, `"mac":2`, `"hook":false`,
		`"branch":"feature/Login_Baru#12"`, `"blank":["MIDTRANS_SERVER_KEY","MAIL_PASSWORD"]`, `"subject":"Tambah masuk lewat email"`, `"error":"migrasi database gagal"`} {
		if code != 200 || !strings.Contains(b, want) {
			t.Errorf("%d without %s: %s", code, want, b)
		}
	}
	// What lab says is limited once more: a value of a key, an unknown state and a copy of another site do not get through.
	o.SetPreview("list", `{"limits":{"site":"lima"},"copies":[{"name":"demo-x","parent":"demo","branch":"x","state":"HACKED","commit":"<script>","data":"","error":"DB_PASSWORD=rahasia123","blank":["STRIPE_SECRET","STRIPE_SECRET=sk_live_1","sk_live_1"],"net_until":-7},
		{"name":"../x","parent":"demo","branch":"x"},{"name":"lain-x","parent":"lain","branch":"x"}]}`)
	_, b = o.GetJSON("/api/sites/demo/previews")
	for _, bad := range []string{"HACKED", "script", "rahasia123", "sk_live", "../x", "lain-x"} {
		if strings.Contains(b, bad) {
			t.Errorf("%s gets through: %s", bad, b)
		}
	}
	if !strings.Contains(b, `"state":"stuck"`) || !strings.Contains(b, `"data":"copy"`) || !strings.Contains(b, `"net_until":-1`) || !strings.Contains(b, `"blank":["STRIPE_SECRET"]`) {
		t.Error(b)
	}
	o.FailPreview(true)
	if code, b := o.GetJSON("/api/sites/demo/previews"); code != 502 || !strings.Contains(b, "catatan salinan rusak") || strings.Contains(b, "macpanel:") {
		t.Errorf("the reason of lab: %d %s", code, b)
	}
}

func TestPreviewsCheckNeverSaysYesWithoutAReason(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	if code, b := o.GetJSON("/api/sites/demo/previews/check"); code != 200 || !strings.Contains(b, `"ok":true`) || !strings.Contains(b, `"bytes":224000000`) || !strings.Contains(b, `"warn":["real_data"]`) {
		t.Errorf("%d %s", code, b)
	}
	for body, want := range map[string]string{
		`{"ok":false,"why":"many_db"}`: `"ok":false,"why":"many_db"`, `{"ok":true,"why":"disk"}`: `"ok":false,"why":"disk"`, `{"ok":false,"why":""}`: `"ok":false,"why":"unknown"`,
		`{"ok":true,"why":"<b>"}`: `"ok":false,"why":"unknown"`, `{}`: `"ok":false,"why":"unknown"`,
	} {
		o.SetPreview("check", body)
		if _, b := o.GetJSON("/api/sites/demo/previews/check"); !strings.Contains(b, want) {
			t.Errorf("%s: %s", body, b)
		}
	}
}

func TestPreviewBranchesCarryTheAddressTheyWouldGet(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	if err := os.WriteFile(o.App.SiteFile("demo-pembayaran"), []byte("server { root /x; }"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(o.App.Wwwroot, "demo-gudang"), 0o755); err != nil {
		t.Fatal(err)
	}
	// "" = the plain name is too long, empty or taken, so it ends in a hash. `macpanel preview create` has the same rule.
	long := strings.Repeat("x", 60)
	want := map[string]string{"feature/keranjang": "demo-feature-keranjang", "feature/Login_Baru#12": "", "feature/login": "demo-feature-login", "日本語": "", "pembayaran": "", "gudang": "", long: "", "fix/ongkir@2": "demo-fix-ongkir-2"}
	rows := []string{`{"name":"-force","commit":"1"}`, `{"name":"a..b"}`, `{"name":"a b"}`}
	for n := range want {
		cp := ""
		if n == "feature/Login_Baru#12" {
			cp = loginCopy
		}
		rows = append(rows, fmt.Sprintf(`{"name":%q,"commit":"4f1c2ab","copy":%q}`, n, cp))
	}
	o.SetPreview("branches", `{"default":"main","branches":[`+strings.Join(rows, ",")+`]}`)
	var d struct {
		Default  string
		Branches []struct{ Name, Commit, Copy, Address string }
	}
	code, b := o.GetJSON("/api/sites/demo/previews/branches")
	if code != 200 || json.Unmarshal([]byte(b), &d) != nil || d.Default != "main" || len(d.Branches) != len(want) {
		t.Fatalf("%d %s", code, b)
	}
	hashed := regexp.MustCompile(`^demo-([a-z0-9-]+-)?[0-9a-f]{4}$`)
	for _, x := range d.Branches {
		switch {
		case x.Copy != "":
			if x.Address != "" || x.Copy != loginCopy {
				t.Errorf("%+v", x)
			}
		case want[x.Name] != "" && x.Address != want[x.Name], want[x.Name] == "" && !hashed.MatchString(x.Address), len(x.Address) > 30:
			t.Errorf("%q gets %q", x.Name, x.Address)
		}
	}
	o.FailPreview(true)
	if code, b := o.GetJSON("/api/sites/demo/previews/branches"); code != 502 || !strings.Contains(b, "server Git tidak menjawab") {
		t.Errorf("%d %s", code, b)
	}
}

func TestPreviewActionsSendExactlyTheAgreedCommands(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	for _, c := range []struct{ path, body, want string }{
		{"/api/sites/demo/previews", `{"branch":"feature/keranjang","data":"copy","uploads":true}`, "[preview][create][demo][--branch][feature/keranjang][--data][copy][--uploads]"},
		{"/api/sites/demo/previews", `{"branch":"日本語#1","data":"empty"}`, "[preview][create][demo][--branch][日本語#1][--data][empty]"},
		{"/api/sites/demo/previews", `{"branch":"b","data":"empty","uploads":true}`, "[preview][create][demo][--branch][b][--data][empty][--uploads]"},
		{"/api/sites/demo/previews/settings", `{"auto":false}`, "[preview][settings][demo][--auto][off]"},
		{"/api/sites/demo/previews/settings", `{"auto":true,"steps":["composer_install","node_build"]}`, "[preview][settings][demo][--auto][on][--steps][composer_install,node_build]"},
		{"/api/sites/" + loginCopy + "/preview/update", `{}`, "[preview][update][" + loginCopy + "]"},
		{"/api/sites/" + loginCopy + "/preview/refill", `{}`, "[preview][refill][" + loginCopy + "]"},
		{"/api/sites/" + ongkirCopy + "/preview/keep", `{}`, "[preview][keep][" + ongkirCopy + "]"},
		{"/api/sites/" + ongkirCopy + "/preview/net", `{"for":"1h"}`, "[preview][net][" + ongkirCopy + "][--for][1h]"},
		{"/api/sites/" + ongkirCopy + "/preview/net", `{"for":"8h"}`, "[preview][net][" + ongkirCopy + "][--for][8h]"},
		{"/api/sites/" + ongkirCopy + "/preview/net", `{"for":"always"}`, "[preview][net][" + ongkirCopy + "][--for][always]"},
		{"/api/sites/" + ongkirCopy + "/preview/net", `{"for":"off"}`, "[preview][net][" + ongkirCopy + "][--for][off]"},
		{"/api/sites/" + ongkirCopy + "/preview/remove", `{"confirm":"` + ongkirCopy + `"}`, "[preview][remove][" + ongkirCopy + "]"},
	} {
		before := o.Calls()
		code, b := o.Post(c.path, c.body)
		o.App.BG.Wait()
		if got := strings.TrimSpace(ranSince(o, before)); code/100 != 2 || got != c.want {
			t.Errorf("%s %s: %d %s\n ran %s\nwant %s", c.path, c.body, code, b, got, c.want)
		}
	}
}

func TestPreviewActionsRefuseWhatIsNotValid(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	before := o.Calls()
	create, settings := "/api/sites/demo/previews", "/api/sites/demo/previews/settings"
	for _, c := range []struct {
		path, body string
		code       int
	}{
		{create, `{"branch":"fix/ongkir","data":"copy"}`, 409}, {create, `{"branch":"a","data":"semua"}`, 400}, {create, `{"branch":"a"}`, 400},
		{create, `{"branch":"-x","data":"copy"}`, 400}, {create, `{"branch":"--data","data":"copy"}`, 400}, {create, `{"branch":"a..b","data":"copy"}`, 400},
		{create, `{"branch":"a\u202eb","data":"copy"}`, 400}, {create, `{"branch":"a/.b","data":"copy"}`, 400}, {create, `{"branch":"a@{1}","data":"copy"}`, 400}, {create, `{"branch":"","data":"copy"}`, 400},
		{"/api/sites/tidakada/previews", `{"branch":"a","data":"copy"}`, 404},
		{"/api/sites/" + loginCopy + "/previews", `{"branch":"a","data":"copy"}`, 409}, // a copy of a copy
		{settings, `{}`, 400}, {settings, `{"steps":[]}`, 400}, {settings, `{"steps":["a b"]}`, 400},
		{"/api/sites/" + ongkirCopy + "/preview/refill", `{}`, 409}, // started empty, and stays without real data
		{"/api/sites/" + ongkirCopy + "/preview/net", `{"for":"2h"}`, 400}, {"/api/sites/" + ongkirCopy + "/preview/net", `{}`, 400},
		{"/api/sites/" + ongkirCopy + "/preview/remove", `{}`, 400}, {"/api/sites/" + ongkirCopy + "/preview/remove", `{"confirm":"demo"}`, 400},
		{"/api/sites/demo/preview/update", `{}`, 404}, {"/api/sites/demo/preview/remove", `{"confirm":"demo"}`, 404}, // the parent is not a copy
	} {
		if code, b := o.Post(c.path, c.body); code != c.code {
			t.Errorf("%s %s: %d, want %d: %s", c.path, c.body, code, c.code, b)
		}
	}
	for _, p := range []string{"", "/check", "/branches"} {
		if code, b := o.GetJSON("/api/sites/" + loginCopy + "/previews" + p); code != 409 {
			t.Errorf("a copy has no copies, GET %q: %d %s", p, code, b)
		}
	}
	o.SetCopies("{rusak")
	if code, _ := o.Post("/api/sites/"+ongkirCopy+"/preview/remove", `{"confirm":"`+ongkirCopy+`"}`); code != 409 {
		t.Errorf("a record that cannot be read: %d", code)
	}
	o.App.BG.Wait()
	if got := ranSince(o, before); got != "" {
		t.Errorf("a refused request ran %s", got)
	}
}

func TestCopiesAreMarkedInTheSiteList(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	var d struct {
		Sites []struct {
			Name string
			Copy *struct{ Parent, Branch, State string }
		}
	}
	_, b := o.GetJSON("/api/sites")
	if err := json.Unmarshal([]byte(b), &d); err != nil {
		t.Fatal(err, b)
	}
	copies := map[string]string{}
	for _, s := range d.Sites {
		if s.Copy != nil {
			copies[s.Name] = s.Copy.Parent + " " + s.Copy.Branch + " " + s.Copy.State
		}
	}
	if len(copies) != 2 || copies[loginCopy] != "demo feature/Login_Baru#12 ok" || copies[ongkirCopy] != "demo fix/ongkir failed" {
		t.Errorf("%v", copies)
	}
}

func TestTheRecordOfCopiesIsReadLeniently(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.SetCopies(`{"limits":"x","sites":{"demo":{"auto":"ya"}},"copies":{"demo-a":{"parent":"demo","branch":5,"state":"ok"},"demo-b":7,"../x":{"parent":"demo"}}}`)
	all, ok := o.App.Copies()
	names := []string{}
	for n := range all.By {
		names = append(names, n)
	}
	slices.Sort(names)
	if !ok || strings.Join(names, " ") != "demo-a demo-b" || all.By["demo-a"].Parent != "demo" || all.RemindDays() != 14 {
		t.Errorf("%v %+v", ok, all)
	}
	o.SetCopies("")
	if all, ok := o.App.Copies(); !ok || len(all.By) != 0 {
		t.Error("no file = no copies")
	}
	if (core.Copy{Data: "lain"}).RealData() != true {
		t.Error("an unknown kind of data counts as real data")
	}
}
