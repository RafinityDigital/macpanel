package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const (
	agePub   = "age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p" // the example in the age README
	fakeDest = `case "$1 $2 $3" in
"backup dest status") printf '{"configured":false,"secrets":true,"age":{"key":"age1ql3z7hjy54pw…mcac8p","ok":true,"installed":false}}';;
"backup dest set") echo "OK: tersimpan. Berlaku pada backup berikutnya (macpanel backup run).";;
"backup dest install-age") echo "OK: age terpasang";;
*) echo "ok $1 $2";;
esac`
)

func TestBackupSecretsStatusIsReadable(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDest)
	code, body := o.GetJSON("/api/backups/secrets")
	if code != 200 || strings.TrimSpace(body) != `{"key":"age1ql3z7hjy54pw…mcac8p","ok":true,"installed":false}` {
		t.Fatalf("%d %s", code, body)
	}
	// An older `lab` does not send this part. "Not set up" would be wrong when it simply could not be read.
	o = testenv.NewOpsEnv(t, `printf '{"configured":false,"secrets":true}'`)
	if code, body := o.GetJSON("/api/backups/secrets"); code != 502 {
		t.Fatalf("unreadable state: %d %s", code, body)
	}
}

func TestBackupSecretsSetAndTurnOff(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDest)
	if code, _ := o.Post("/api/backups/secrets", `{"recipient":"`+agePub+`"}`); code != 403 || strings.Contains(o.Calls(), "[dest][set]") {
		t.Fatalf("without the password: %d %q", code, o.Calls())
	}
	o.Stepup()
	if code, body := o.Post("/api/backups/secrets", `{"recipient":" `+agePub+`\n"}`); code != 200 || !strings.Contains(body, `"status":"ok"`) {
		t.Fatalf("saving: %d %s", code, body)
	}
	if code, body := o.Post("/api/backups/secrets", `{"recipient":""}`); code != 200 {
		t.Fatalf("turning off: %d %s", code, body)
	}
	c := o.Calls()
	for _, want := range []string{"[backup][dest][set][--age-recipient][" + agePub + "]", "[backup][dest][set][--age-recipient][]"} {
		if !strings.Contains(c, want) {
			t.Errorf("missing %s in %q", want, c)
		}
	}
	// The audit trail must show who switched to which key: whoever holds its private half can open the secrets.
	_, audit := o.GetJSON("/api/audit")
	for _, want := range []string{`"backup_secrets_on"`, "age1ql3z7hjy54pw…mcac8p", `"backup_secrets_off"`} {
		if !strings.Contains(audit, want) {
			t.Errorf("audit without %s: %s", want, audit)
		}
	}
	// An empty body is not a request to turn it off.
	if code, _ := o.Post("/api/backups/secrets", `{}`); code != 400 {
		t.Errorf("without recipient: %d, want 400", code)
	}
}

func TestBackupSecretsNeverRepeatAPrivateKey(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDest)
	o.Stepup()
	secret := strings.Repeat("Q", 58)
	for _, bad := range []string{
		"AGE-SECRET-KEY-1" + secret, strings.ToLower("AGE-SECRET-KEY-PQ-1" + secret),
		"# public key: " + agePub + "\\nAGE-SECRET-KEY-1" + secret, agePub[:61] + "q", "--dir", agePub + " " + secret,
	} {
		code, body := o.Post("/api/backups/secrets", `{"recipient":"`+bad+`"}`)
		if code != 400 || strings.Contains(strings.ToUpper(body), "QQQQ") {
			t.Errorf("%.24s...: %d %s", bad, code, body)
		}
	}
	_, audit := o.GetJSON("/api/audit")
	_, jobs := o.GetJSON("/api/jobs")
	if seen := strings.ToUpper(o.Calls() + audit + jobs); strings.Contains(seen, "QQQQ") || strings.Contains(o.Calls(), "[dest][set]") {
		t.Fatalf("private key content left in arguments, audit or jobs: %q", o.Calls())
	}
}

func TestBackupSecretsToolInstallsInTheBackground(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDest)
	if code, _ := o.Post("/api/backups/secrets/install", `{}`); code != 403 {
		t.Fatalf("without the password: %d", code)
	}
	o.Stepup()
	code, body := o.Post("/api/backups/secrets/install", `{}`)
	if code != 202 || !strings.Contains(body, `"job"`) {
		t.Fatalf("%d %s", code, body)
	}
	o.App.BG.Wait()
	if !strings.Contains(o.Calls(), "[backup][dest][install-age]") {
		t.Fatalf("lab was not called: %q", o.Calls())
	}
}
