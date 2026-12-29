package testenv

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

// The test copies of demo as `macpanel preview` answers about them. The names, the shapes and the exit codes are the agreement between the panel and
// cli/labcli/preview.py; a test that needs another answer writes the file of that answer (SetPreview).
const (
	PreviewRecord = `{"version":1,"limits":{"site":5,"mac":10,"free_gb":10,"remind_days":14},
"sites":{"demo":{"auto":true,"data":"copy","uploads":true,"steps":["composer_install","artisan_migrate"],"blank":[]}},
"copies":{"demo-feature-login-baru-12":{"parent":"demo","branch":"feature/Login_Baru#12","php":"8.4","engine":"mariadb","db":"demo_feature_login_baru_12","data":"copy","state":"ok","commit":"4f1c2ab","created":1799990000,"pushed":1799990000,"kept":0,"open_until":0,"error":""},
"demo-fix-ongkir":{"parent":"demo","branch":"fix/ongkir","php":"8.4","engine":"mariadb","db":"demo_fix_ongkir","data":"empty","state":"failed","commit":"90be1d7","created":1799980000,"pushed":1799980000,"kept":0,"open_until":0,"error":"x"}}}`

	PreviewList = `{"limits":{"site":5,"mac":10,"free_gb":10,"remind_days":14},"sites":{"demo":{"auto":true,"steps":["composer_install","artisan_migrate"]}},"copies":[
{"name":"demo-feature-login-baru-12","parent":"demo","branch":"feature/Login_Baru#12","kind":"laravel","state":"ok","commit":"4f1c2ab","subject":"Tambah masuk lewat email","created":1799990000,"updated":1799990000,"pushed":1799990000,"opened":1799995000,"kept":0,"data":"copy","uploads":true,"size":457000000,"net_until":0,"public":false,"gone":false,"old":false,"blank":["MIDTRANS_SERVER_KEY","MAIL_PASSWORD"],"error":""},
{"name":"demo-fix-ongkir","parent":"demo","branch":"fix/ongkir","kind":"laravel","state":"failed","commit":"90be1d7","subject":"Hitung ongkir per kota","created":1799980000,"updated":1799985000,"pushed":1799980000,"opened":0,"kept":0,"data":"empty","uploads":false,"size":422000000,"net_until":0,"public":false,"gone":true,"old":false,"blank":[],"error":"migrasi database gagal"}]}`

	PreviewBranches = `{"default":"main","branches":[{"name":"main","commit":"1111111","copy":""},{"name":"feature/Login_Baru#12","commit":"4f1c2ab","copy":"demo-feature-login-baru-12"},{"name":"feature/keranjang","commit":"2222222","copy":""}]}`

	PreviewCheck = `{"ok":true,"why":"","kind":"laravel","db":{"engine":"mariadb","bytes":224000000},"uploads":1930000000,"free":80000000000,"count":2,"warn":["real_data"]}`
)

const fakePreview = `D=$(dirname "$0")
case "$1 $2" in
"preview list") [ -f "$D/preview-fail" ] && { echo "macpanel: catatan salinan rusak" >&2; exit 1; }; cat "$D/preview-list.json";;
"preview branches") [ -f "$D/preview-fail" ] && { echo "macpanel: server Git tidak menjawab" >&2; exit 1; }; cat "$D/preview-branches.json";;
"preview check") cat "$D/preview-check.json";;
"preview create") [ -f "$D/preview-fail" ] && { echo "salin folder"; echo "macpanel: ruang disk kurang" >&2; exit 1; }; echo "salin folder"; echo "OK: salinan $3-baru siap. Buka https://$3-baru.lab";;
"preview update"|"preview refill"|"preview remove") [ -f "$D/preview-fail" ] && { echo "macpanel: migrasi database gagal" >&2; exit 1; }; echo "OK: $3";;
"preview keep"|"preview net"|"preview settings") echo "OK: $3";;
"db list") printf 'PostgreSQL:\n  proj\n';;
*) echo "ok $1 $2";;
esac`

// NewPreviewEnv: demo is a site with a repository and two test copies: one is fine and holds real data, the other started empty and failed to update.
func NewPreviewEnv(t *testing.T) *opsEnv {
	t.Helper()
	o := NewOpsEnv(t, fakePreview)
	o.App.LongTimeout = 20 * time.Second
	o.SetPreview("list", PreviewList)
	o.SetPreview("branches", PreviewBranches)
	o.SetPreview("check", PreviewCheck)
	o.SetCopies(PreviewRecord)
	for _, name := range []string{"demo-feature-login-baru-12", "demo-fix-ongkir"} {
		o.write("sites/"+name+".conf", "server {\n    root "+o.Home+"/Developer/"+name+"/public;\n    fastcgi_pass unix:/opt/homebrew/var/run/macpanel-preview/"+name+"/php-fpm-dev-8.4.sock;\n}")
		o.write("Developer/"+name+"/public/index.php", "<?php\n")
		o.write("Developer/"+name+"/.env", "APP_NAME=Toko\n")
		o.write("Developer/"+name+"/.git/config", "[core]\n\tbare = false\n[remote \"origin\"]\n\turl = git@github.com:Tim/Toko.git\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n[branch \"main\"]\n\tremote = origin\n")
	}
	return o
}

// SetPreview replaces the answer of `macpanel preview list|branches|check --json`.
func (o *opsEnv) SetPreview(what, body string) { o.write("preview-"+what+".json", body) }

// SetCopies writes the record of the test copies, which the panel reads by itself. "" removes it.
func (o *opsEnv) SetCopies(record string) {
	if record == "" {
		os.Remove(filepath.Join(o.Home, "server/preview/preview.json"))
		return
	}
	o.write("server/preview/preview.json", record)
}

// FailPreview makes every `macpanel preview` command fail, or work again.
func (o *opsEnv) FailPreview(on bool) {
	if on {
		o.write("preview-fail", "")
		return
	}
	os.Remove(filepath.Join(o.Home, "preview-fail"))
}

func (o *opsEnv) write(rel, body string) {
	o.t.Helper()
	p := filepath.Join(o.Home, rel)
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		o.t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(body), 0o600); err != nil {
		o.t.Fatal(err)
	}
}
