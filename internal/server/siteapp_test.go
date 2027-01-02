package server_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// An existing Go, Next.js, Node or Python project that becomes a site. `macpanel site app-check` and `site app` themselves are tested in cli/tests; the fake here
// answers with the JSON that both sides agreed on.

const appCheckJSON = `{"ok":true,"why":"","text":"","kind":"node","framework":"express","runtime":"24","versions":["22.23.5","24.22.3"],` +
	`"build":"npm run build","run":"npm start","targets":[],"lock":"npm",` +
	`"env":{"exists":false,"example":".env.example","keys":[{"key":"SESSION_SECRET","value":"","secret":true,"make":true},{"key":"API_KEY","value":"CONTOH","secret":true,"make":false}],"missing":[]},` +
	`"db":{"suggest":"mariadb","keys":["DB_HOST","DB_DATABASE"]},"warn":["binds_all"]}`

func TestAppInstallRefusesBadInputBeforeRunningLab(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	os.WriteFile(filepath.Join(o.App.Wwwroot, "berkas"), []byte("x"), 0o600)
	os.MkdirAll(filepath.Join(o.App.Wwwroot, "-x"), 0o755)
	before := o.Calls()
	good := map[string]any{"name": "toko", "folder": "proj", "kind": "node", "runtime": "24.22.3", "build": "npm run build", "run": "npm start"}
	for _, c := range []struct {
		key  string
		val  any
		code string
	}{
		{"name", "panel", "err.sites.name_lowercase_letters_digits"},
		{"name", "3d-toko", "err.sites.app_project_name_start"},
		{"name", strings.Repeat("x", 31), "err.sites.name_lowercase_letters_digits"},
		{"folder", "", "err.core.folder_does_not_exist"},
		{"folder", "tidak-ada", "err.core.folder_does_not_exist"},
		{"folder", "..", ""}, {"folder", "../outside", ""}, {"folder", "proj/../../outside", ""}, {"folder", "escape", ""}, {"folder", "/etc", ""}, {"folder", ".", ""}, {"folder", "proj\n", ""},
		{"folder", "berkas", "err.core.target_not_folder"},
		{"folder", "-x", "err.sites.app_folder_dash"},
		{"kind", "ruby", "err.sites.app_kind"}, {"kind", "", "err.sites.app_kind"},
		{"runtime", "24; id", "err.sites.runtime_version_eg_24"}, {"runtime", "--x", "err.sites.runtime_version_eg_24"},
		{"port", 80, "err.sites.port_102465535_not_system"}, {"port", 3306, "err.sites.port_102465535_not_system"}, {"port", 9101, "err.sites.port_102465535_not_system"}, {"port", 70000, "err.sites.port_102465535_not_system"},
		{"db", "sqlite", "err.deploy.database_mariadb_mysql_pgsql"},
		{"target", "./cmd/api", "err.sites.app_target"}, // only a Go project has one
		{"run", " ", "err.sites.app_run_empty"},
		{"run", "npm start\nid", "err.sites.app_command_long"}, {"build", strings.Repeat("x", 501), "err.sites.app_command_long"},
		{"run", "npm start && id", "err.sites.app_command_shell"}, {"build", "npm run build | tee x", "err.sites.app_command_shell"}, {"run", "npm start; id", "err.sites.app_command_shell"}, {"run", "node $FILE", "err.sites.app_command_shell"}, {"run", "npm start > log", "err.sites.app_command_shell"}, {"run", "npm start &", "err.sites.app_command_shell"},
		{"env", map[string]string{"A B": "RAHASIA9"}, "err.sites.app_env_key"}, {"env", map[string]string{"RAHASIA9=x\nB": "x"}, "err.sites.app_env_key"},
		{"env", map[string]string{"A": "RAHASIA9\x00"}, "err.sites.env_content_limited_64"}, {"env", map[string]string{"A": strings.Repeat("x", 64<<10)}, "err.sites.env_content_limited_64"},
		{"lain", "x", ""},
	} {
		in := map[string]any{c.key: c.val}
		for k, v := range good {
			if _, set := in[k]; !set {
				in[k] = v
			}
		}
		body, _ := json.Marshal(in)
		code, b := o.Post("/api/sites/app", string(body))
		if code != 400 || !strings.Contains(b, c.code) || strings.Contains(b, "RAHASIA9") {
			t.Errorf("%s=%.40q -> %d %s", c.key, c.val, code, b)
		}
	}
	for _, target := range []string{"cmd/api", "./../x", "./a b", "./-x", "/etc", "./a//b"} {
		if code, b := o.Post("/api/sites/app", `{"name":"toko","folder":"proj","kind":"go","target":"`+target+`"}`); code != 400 || !strings.Contains(b, "err.sites.app_target") {
			t.Errorf("target %s -> %d %s", target, code, b)
		}
	}
	if code, b := o.Post("/api/sites/app", `{"name":"toko","folder":"proj","kind":"go","target":"./cmd/api"}`); code != 400 || !strings.Contains(b, "err.sites.app_run_empty") {
		t.Errorf("macpanel refuses an empty command for Go too: %d %s", code, b)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called: %s", o.Calls()[len(before):])
	}
}

// A field that app-check shows must also be accepted when it is sent back.
func TestAppSettingWithADotInItsName(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	os.MkdirAll(filepath.Join(o.App.Wwwroot, "proj"), 0o755)
	if code, b := o.Post("/api/sites/app", `{"name":"toko","folder":"proj","kind":"node","run":"npm start","env":{"mail.from":"x"}}`); code >= 300 {
		t.Errorf("%d %s", code, b)
	}
}

// Everything that was typed goes through stdin. What the arguments, the job, its progress and the audit log keep must hold none of the settings, also when the
// build or the app prints them itself.
func TestAppInstallKeepsTheSettingsOutOfEverythingThatIsStored(t *testing.T) {
	secret, pem := strings.Repeat("ab", 6), "-----BEGIN PRIVATE KEY-----\nbaris/pertama+kunci==\nbaris/kedua+kunci==\n-----END PRIVATE KEY-----"
	o := testenv.NewOpsEnv(t, `printf '== build ==\nSESSION_SECRET is `+secret+`\nbaris/kedua+kunci==\nmail to ops@contoh.example, mode production\n`+secret[:7]+`'
if [ "$3" = gagal ]; then sleep 3; printf '\nmacpanel: aplikasinya berhenti: `+secret+` ditolak\n'; exit 1; fi
printf '\nOK: %s berjalan. Buka https://%s.lab\n' "$3" "$3"`)
	o.App.LongTimeout = 20 * time.Second
	o.Stepup()
	send := func(name string) int64 {
		t.Helper()
		body, _ := json.Marshal(map[string]any{"name": name, "folder": "~/Developer/proj", "kind": "node", "runtime": "24.22.3", "build": " npm run build ", "run": "npm start", "port": 3200, "db": "mariadb",
			"env": map[string]string{"SESSION_SECRET": secret, "TLS_PEM": pem, "MAIL_TO": "ops@contoh.example", "NODE_ENV": "production", "APP_URL": "https://" + name + ".lab", "NAMA": name}})
		c, b := o.Post("/api/sites/app", string(body))
		if c != 202 {
			t.Fatalf("%d %s", c, b)
		}
		return testenv.JobID(t, b)
	}
	clean := func(where, text string) {
		t.Helper()
		for _, x := range []string{secret, "baris/kedua", "ops@contoh"} {
			if strings.Contains(text, x) {
				t.Errorf("%s holds a setting: %s", where, text)
			}
		}
	}
	ok := o.WaitJob(send("toko"))
	if ok.Status != "ok" || ok.Action != "site_app toko <- proj" || !strings.Contains(ok.Output, "mode production") || !strings.Contains(ok.Output, "OK: toko berjalan. Buka https://toko.lab") {
		t.Errorf("%+v", ok)
	}
	clean("the job", ok.Output)

	id, seen := send("gagal"), ""
	for end := time.Now().Add(15 * time.Second); time.Now().Before(end); time.Sleep(50 * time.Millisecond) {
		_, b := o.GetJSON("/api/jobs/" + testenv.Itoa(id))
		clean("the progress", b)
		if strings.Contains(b, "== build ==") && strings.Contains(b, `"berjalan"`) {
			seen = b
		}
		if strings.Contains(b, `"gagal"`) {
			break
		}
	}
	if seen == "" || strings.Contains(seen, secret[:7]) {
		t.Errorf("progress is shown without the half of a line that is still being written: %s", seen)
	}
	if j := o.WaitJob(id); j.Status != "gagal" || !strings.Contains(j.Output, "macpanel: aplikasinya berhenti: [disamarkan] ditolak") {
		t.Errorf("%+v", j)
	}
	_, jobs := o.GetJSON("/api/jobs")
	_, audit := o.GetJSON("/api/audit")
	clean("the list of jobs", jobs)
	clean("the audit log", audit)
	if !strings.Contains(audit, `"site_app"`) {
		t.Errorf("not in the audit log: %s", audit)
	}

	call, stdin, _ := strings.Cut(o.Calls()[strings.Index(o.Calls(), "CALL:[site][app]"):], " STDIN=")
	if call != "CALL:[site][app][toko][--folder][proj]" {
		t.Errorf("argv: %s", call)
	}
	var got struct {
		Kind, Runtime, Build, Run, Target, DB string
		Port                                  int
		Env                                   map[string]string
	}
	if err := json.NewDecoder(strings.NewReader(strings.TrimPrefix(stdin, "["))).Decode(&got); err != nil {
		t.Fatalf("stdin: %v %s", err, stdin)
	}
	if got.Env["SESSION_SECRET"] != secret || got.Env["TLS_PEM"] != pem || got.Build != "npm run build" || got.Port != 3200 || got.DB != "mariadb" || got.Kind != "node" || got.Runtime != "24.22.3" {
		t.Errorf("stdin: %+v", got)
	}
}

func TestAppCheckAnswersWhatTheFormNeeds(t *testing.T) {
	long := strings.Repeat("ab", 24) // what Scrub would take for a token
	o := testenv.NewOpsEnv(t, `case "$3" in rusak) echo "macpanel: folder itu tidak terbaca" >&2; exit 1;; diam) exit 1;; proj) printf '%s' '{"ok":false,"why":"unsupported","text":"Ruby"}';; *) printf '%s' '`+strings.Replace(appCheckJSON, "CONTOH", long, 1)+`';; esac`)
	for _, d := range []string{"org/api", "rusak", "diam"} {
		os.MkdirAll(filepath.Join(o.App.Wwwroot, d), 0o755)
	}
	var want, got map[string]any
	json.Unmarshal([]byte(strings.Replace(appCheckJSON, "CONTOH", long, 1)), &want)
	for _, folder := range []string{"org/api", "~/Developer/org/api", o.App.Wwwroot + "/org/api"} {
		c, b := o.GetJSON("/api/sites/app?folder=" + folder)
		got = nil
		if json.Unmarshal([]byte(b), &got); c != 200 || testenv.JsonStr(jsonOf(got)) != testenv.JsonStr(jsonOf(want)) {
			t.Errorf("%s: %d\ngot  %s\nwant %s", folder, c, b, jsonOf(want))
		}
	}
	if n := strings.Count(o.Calls(), "CALL:[site][app-check][org/api][--json]"); n != 3 {
		t.Errorf("argv: %s", o.Calls())
	}
	if c, b := o.GetJSON("/api/sites/app?folder=proj"); c != 200 || !strings.Contains(b, `"versions":[]`) || !strings.Contains(b, `"keys":[]`) || strings.Contains(b, "null") {
		t.Errorf("a short answer keeps its lists: %d %s", c, b)
	}
	if c, b := o.GetJSON("/api/sites/app?folder=rusak"); c != 502 || !strings.Contains(b, "folder itu tidak terbaca") {
		t.Errorf("the reason must reach the screen: %d %s", c, b)
	}
	if c, b := o.GetJSON("/api/sites/app?folder=diam"); c != 502 || !strings.Contains(b, "err.sites.app_could_not_check") {
		t.Errorf("%d %s", c, b)
	}
	before := o.Calls()
	for _, folder := range []string{"", "..", "../outside", "escape", "tidak-ada", "/etc"} {
		if c, b := o.GetJSON("/api/sites/app?folder=" + folder); c != 400 {
			t.Errorf("%q: %d %s", folder, c, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("lab was called: %s", o.Calls()[len(before):])
	}
}

func jsonOf(v any) string { b, _ := json.Marshal(v); return string(b) }

// The example file of a project can hold a real key by mistake of its author, and installing runs code: neither is for accounts that only look, for operators,
// or for tokens below "full".
func TestWhoMayInstallAnApp(t *testing.T) {
	o := testenv.NewOpsEnv(t, `printf '%s' '`+appCheckJSON+`'`)
	const check, body = "/api/sites/app?folder=proj", `{"name":"toko","folder":"proj","kind":"node","run":"npm start"}`
	if c, b := o.Post("/api/sites/app", body); c != 403 || !strings.Contains(b, "kata sandi ulang") {
		t.Errorf("without the password again: %d %s", c, b)
	}
	o.Stepup()
	for scope, want := range map[string]int{"read": 403, "operate": 403, "full": 200} {
		tok, _ := o.MkToken(scope)
		if c, b := o.Bearer("GET", check, "", tok); c != want {
			t.Errorf("check with a %s token: %d %s", scope, c, b)
		}
		if c, b := o.Bearer("POST", "/api/sites/app", body, tok); (c == 202) != (scope == "full") {
			t.Errorf("install with a %s token: %d %s", scope, c, b)
		}
	}
	o.App.BG.Wait()
	before := o.Calls()
	for _, role := range []string{"viewer", "operator"} {
		o.App.Store.DB.Exec("UPDATE users SET role=?, role_id=1", role)
		if c, b := o.GetJSON(check); c != 403 {
			t.Errorf("%s may check: %d %s", role, c, b)
		}
		if c, b := o.Post("/api/sites/app", body); c != 403 {
			t.Errorf("%s may install: %d %s", role, c, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("lab was called: %s", o.Calls()[len(before):])
	}
}

// The clone of an app ends with a line for the UI. In the list of jobs the reason stays the sentence for the user.
func TestReasonOfACloneThatNeedsTheNextStep(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo "== klon repositori =="; echo "SEBAGIAN BERHASIL. Kodenya ada di ~/MacPanel/wwwroot/api"; echo "LANJUT: api"; exit 3`)
	o.Stepup()
	_, b := o.Post("/api/sites/git", `{"name":"api","url":"https://git.contoh.example/tim/api"}`)
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "sebagian" || !strings.HasSuffix(j.Output, "LANJUT: api\n") {
		t.Errorf("the UI needs the last line: %+v", j)
	}
	if _, b := o.GetJSON("/api/jobs"); !strings.Contains(b, `"reason":"SEBAGIAN BERHASIL. Kodenya ada di`) {
		t.Errorf("%s", b)
	}
}

// The folder of an app can have another name than its site (org/laporan, site "laporan"). Only the definition of the worker says so, never a file in the project.
func TestEnvOfAnAppInAFolderWithAnotherName(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for _, d := range []string{"org/laporan & arsip", "lain"} {
		os.MkdirAll(filepath.Join(o.App.Wwwroot, d), 0o755)
	}
	os.WriteFile(filepath.Join(o.App.Wwwroot, "org/laporan & arsip/.env"), []byte("ISI=benar\n"), 0o600)
	os.WriteFile(filepath.Join(o.Home, "outside/.env"), []byte("ISI=luar\n"), 0o600)
	os.WriteFile(filepath.Join(o.App.SitesDir, "laporan.conf"), []byte("server {\n    location / { proxy_pass http://127.0.0.1:3100; }\n}"), 0o600)
	agents, off := filepath.Join(o.Home, "Library/LaunchAgents"), filepath.Join(o.Home, ".config/macminiops/disabled-tasks")
	os.MkdirAll(agents, 0o755)
	os.MkdirAll(off, 0o755)
	worker := func(dir, record string) {
		os.WriteFile(filepath.Join(agents, "com.lab.worker.laporan.plist"), []byte(`<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>
	<key>Label</key>
	<string>com.lab.worker.laporan</string>
`+record+`	<key>WorkingDirectory</key>
	<string>`+dir+`</string>
</dict></plist>`), 0o600)
	}
	const record = "\t<key>LabApp</key>\n\t<dict>\n\t\t<key>kind</key>\n\t\t<string>python</string>\n\t</dict>\n"
	worker(o.App.Wwwroot+"/org/laporan &amp; arsip", record)
	if c, b := o.GetJSON("/api/sites/laporan/env"); c != 200 || !strings.Contains(b, "ISI=benar") {
		t.Errorf("%d %s", c, b)
	}
	os.Rename(filepath.Join(agents, "com.lab.worker.laporan.plist"), filepath.Join(off, "com.lab.worker.laporan.plist"))
	if c, b := o.GetJSON("/api/sites/laporan/env"); c != 200 || !strings.Contains(b, "ISI=benar") {
		t.Errorf("while its worker is turned off: %d %s", c, b)
	}
	os.Remove(filepath.Join(off, "com.lab.worker.laporan.plist"))
	worker(o.App.Wwwroot+"/org/laporan &amp; arsip", "") // a worker that the owner made: the panel does not know what is in its folder
	if c, b := o.GetJSON("/api/sites/laporan/env"); c != 400 || !strings.Contains(b, "err.sites.no_known_project_folder") {
		t.Errorf("a worker without the record: %d %s", c, b)
	}
	worker(o.Home+"/outside", record)
	if c, b := o.GetJSON("/api/sites/laporan/env"); c != 400 || strings.Contains(b, "luar") {
		t.Errorf("a folder outside wwwroot: %d %s", c, b)
	}
}
