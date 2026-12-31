package testenv

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

// The isolated site demo as `macpanel isolate` answers about it. The shapes are the agreement between the panel and cli/labcli/isolate.py.
const (
	IsolateRecord = `{"version":1,"sites":{"demo":{"on":true,"since":1799990000,"trial_until":0,"rules":1,"allow":[{"kind":"read","what":"/srv/data","at":1799990100}],"dir":"/x","php":"8.4"},"api":{"on":false,"since":0,"trial_until":0,"rules":0,"allow":[]}}}`

	IsolateStatus = `{"damaged":false,"sites":{"demo":{"state":"on","why":"","since":1799990000,"trial_until":0,"allow":[{"kind":"read","what":"/srv/data","at":1799990100}]}}}`

	IsolateDenied = `{"readable":true,"rows":[
{"program":"php-fpm","op":"file-read-data","what":"/srv/other/a.txt","times":3,"trial":false,"never":false,"offer":["read","/srv/other"],"first":1799991000,"last":1799992000},
{"program":"sh","op":"file-read-data","what":"/srv/keys/id_x","times":1,"trial":false,"never":true,"offer":null,"first":1799991000,"last":1799991000}]}`
)

const fakeIsolate = `D=$(dirname "$0")
case "$1 $2" in
"isolate status") [ -f "$D/isolate-fail" ] && exit 1; cat "$D/isolate-status.json";;
"isolate denied") [ -f "$D/denied-fail" ] && exit 1; cat "$D/isolate-denied.json";;
"isolate _php") [ -f "$D/php-fail" ] && { echo "macpanel: PHP situs ini tidak menjawab" >&2; exit 1; }; echo "PHP dimulai";;
"isolate _renew") [ -f "$D/isolate-renewed.json" ] && cp "$D/isolate-renewed.json" "$D/server/isolate/isolate.json"; echo ok;;
"nginx reload") [ -f "$D/fail_reload" ] && { echo "reload gagal"; exit 1; }; echo "reload ok";;
*) echo "OK: $3";;
esac`

// NewIsolateEnv: demo is an isolated PHP site, api is not isolated.
func NewIsolateEnv(t *testing.T) *opsEnv {
	t.Helper()
	o := NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	o.Isolate()
	return o
}

// Isolate does the same in an environment that was made for something else.
func (o *opsEnv) Isolate() {
	o.fake(fakeIsolate)
	o.SetFile("isolate-status.json", IsolateStatus)
	o.SetFile("isolate-denied.json", IsolateDenied)
	o.SetFile("server/isolate/isolate.json", IsolateRecord)
}

// SetFile writes a file in the home folder of the test; "" removes it.
func (o *opsEnv) SetFile(rel, body string) {
	if body == "" {
		os.Remove(filepath.Join(o.Home, rel))
		return
	}
	o.write(rel, body)
}
