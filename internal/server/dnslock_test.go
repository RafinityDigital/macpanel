package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const fakeDNS = `case "$1 $2" in
"dns status") printf '{"state":"open","version":"","brew":"2.93","tailnet":"100.64.0.9","update":[],"plan":{"tlds":["lab"],"answer":"100.64.0.9","listen":["127.0.0.1","100.64.0.9"],"servers":[]},"old_address":"","problem":""}';;
"dns lock"|"dns unlock") if [ "$line" = "salah" ]; then echo "macpanel: password sudo salah" >&2; exit 3; fi; echo "OK: $2, pw=$line";;
*) echo "ok $1 $2";;
esac`

func TestDNSLockStatusPassesThrough(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDNS)
	if c, b := o.GetJSON("/api/dns/lock"); c != 200 || !strings.Contains(b, `"state":"open"`) || !strings.Contains(o.Calls(), "CALL:[dns][status]") {
		t.Fatalf("%d %s", c, b)
	}
}

func TestDNSLockAndUnlockNeedStepUpAndSendThePasswordOnlyViaStdin(t *testing.T) {
	for _, act := range []string{"lock", "unlock"} {
		resetSudoLimiter()
		o := testenv.NewOpsEnv(t, fakeDNS)
		if c, _ := o.Post("/api/dns/"+act, `{"password":"Sandi-Rahasia-123"}`); c == 200 || strings.Contains(o.Calls(), "[dns]["+act+"]") {
			t.Fatalf("%s without step-up must be refused: %d", act, c)
		}
		o.Stepup()
		c, b := o.Post("/api/dns/"+act, `{"password":"Sandi-Rahasia-123"}`)
		if c != 200 || !strings.Contains(o.Calls(), "CALL:[dns]["+act+"][--password-stdin] STDIN=[Sandi-Rahasia-123]") {
			t.Fatalf("%s: %d %s %s", act, c, b, o.Calls())
		}
		if strings.Contains(b, "Sandi-Rahasia-123") {
			t.Fatalf("password leaked in the answer: %s", b)
		}
		if c, _ := o.Post("/api/dns/"+act, `{"password":"salah"}`); c != 403 {
			t.Fatalf("%s wrong password: %d", act, c)
		}
		if _, au := o.GetJSON("/api/audit"); !strings.Contains(au, "dns_"+act) || strings.Contains(au, "Sandi-Rahasia-123") {
			t.Fatalf("audit %s: %s", act, au)
		}
	}
	resetSudoLimiter()
}

func TestDNSLockReachIsAChoiceNotAnArgument(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewOpsEnv(t, fakeDNS)
	o.Stepup()
	for _, reach := range []string{"tailnet", "local"} {
		if c, b := o.Post("/api/dns/lock", `{"password":"x","reach":"`+reach+`"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[dns][lock][--password-stdin][--"+reach+"]") {
			t.Fatalf("%s: %d %s", reach, c, b)
		}
	}
	before := o.Calls()
	for _, reach := range []string{"dry-run", "--tailnet", "TAILNET", "100.64.0.1"} {
		if c, _ := o.Post("/api/dns/lock", `{"password":"x","reach":"`+reach+`"}`); c != 400 {
			t.Errorf("%q must be 400: %d", reach, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("unknown choice reached lab: %s", o.Calls())
	}
	resetSudoLimiter()
}

// Changing the suffix and encrypted DNS write the same configuration, so they must not run together with locking.
func TestDNSLockIsRefusedWhileAnotherChangeRuns(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewOpsEnv(t, fakeDNS)
	o.Stepup()
	o.App.Mu.Lock()
	defer o.App.Mu.Unlock()
	for _, act := range []string{"lock", "unlock"} {
		if c, _ := o.Post("/api/dns/"+act, `{"password":"x"}`); c != 409 || strings.Contains(o.Calls(), "[dns]["+act+"]") {
			t.Fatalf("%s while busy: %d", act, c)
		}
	}
}
