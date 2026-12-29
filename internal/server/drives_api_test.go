package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// fake lab: disk list, usage check (disk9s9 is refused the way the CLI refuses a volume that is not an external disk), actions = ok.
const fakeDrive = `case "$1 $2 $3" in
"sys drive list") printf '{"disks":[{"id":"disk6","name":"HDD","size":500,"bus":"USB","ejectable":true,"volumes":[{"id":"disk6s1","disk":"disk6","name":"HDD - RA","size":500,"fs":"ExFAT","mounted":false,"mount":"","locked":false,"mountable":true}]}]}';;
"sys drive check") if [ "$4" = disk9s9 ]; then echo "macpanel: disk9s9 bukan volume di disk eksternal yang tercolok" >&2; exit 1; fi
  printf '{"id":"%s","disk":"disk4","ok":false,"block":[],"busy":[{"pid":10,"name":"Preview"}],"warn":[],"force_ok":true}' "$4";;
*) echo "ok $1 $2 $3";;
esac`

func TestDrivesListAndCheckAreReadOnly(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDrive)
	if code, body := o.GetJSON("/api/sys/drives"); code != 200 || !strings.Contains(body, `"disk6s1"`) {
		t.Fatalf("GET drives: %d %s", code, body)
	}
	if code, body := o.GetJSON("/api/sys/drive/check?id=disk5s1&eject=1"); code != 200 || !strings.Contains(body, `"Preview"`) {
		t.Fatalf("check: %d %s", code, body)
	}
	c := o.Calls()
	if !strings.Contains(c, "[sys][drive][list]") || !strings.Contains(c, "[sys][drive][check][disk5s1][--eject]") {
		t.Fatalf("wrong arguments: %q", c)
	}
	code, body := o.GetJSON("/api/sys/drive/check?id=disk9s9")
	if code != 400 || !strings.Contains(body, "bukan volume di disk eksternal") || strings.Contains(body, "lab:") {
		t.Fatalf("the reason from the CLI should be passed on without the prefix: %d %s", code, body)
	}
}

func TestDriveIDValidatedBeforeLab(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDrive)
	o.Stepup()
	for _, id := range []string{"", "/dev/disk5s1", "disk5s1;rm", "-force", "disk5s1s1", "disk", "disk5s", "Disk5"} {
		if code, _ := o.GetJSON("/api/sys/drive/check?id=" + id); code != 400 {
			t.Errorf("check %q should give 400, got %d", id, code)
		}
		if code, _ := o.Post("/api/sys/drive", `{"action":"mount","id":`+testenv.JsonQuote(id)+`}`); code != 400 {
			t.Errorf("mount %q should give 400, got %d", id, code)
		}
	}
	for _, a := range []string{"", "format", "erase", "unmountDisk"} {
		if code, _ := o.Post("/api/sys/drive", `{"action":"`+a+`","id":"disk5s1"}`); code != 400 {
			t.Errorf("action %q should give 400, got %d", a, code)
		}
	}
	if code, _ := o.Post("/api/sys/drive", `{"action":"mount","id":"disk6s1","force":true,"confirm":"paksa"}`); code != 400 {
		t.Error("force does not apply to mount")
	}
	if strings.Contains(o.Calls(), "[sys][drive]") {
		t.Fatalf("invalid input must not reach lab: %q", o.Calls())
	}
}

func TestDriveMountRunsAsJobWithoutStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDrive)
	code, body := o.Post("/api/sys/drive", `{"action":"mount","id":"disk6s1"}`)
	if code != 202 {
		t.Fatalf("mount: %d %s", code, body)
	}
	if j := o.WaitJob(testenv.JobID(t, body)); j.Status != "ok" {
		t.Fatalf("job: %+v", j)
	}
	if !strings.Contains(o.Calls(), "[sys][drive][mount][disk6s1] ") {
		t.Fatalf("wrong arguments: %q", o.Calls())
	}
}

func TestDriveUnmountEjectNeedStepUpAndForceNeedsTypedConfirm(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDrive)
	for _, a := range []string{"unmount", "eject"} {
		if code, body := o.Post("/api/sys/drive", `{"action":"`+a+`","id":"disk5s1"}`); code != 403 || !strings.Contains(body, "kata sandi ulang") {
			t.Fatalf("%s without step-up: %d %s", a, code, body)
		}
	}
	o.Stepup()
	if code, _ := o.Post("/api/sys/drive", `{"action":"unmount","id":"disk5s1","force":true}`); code != 400 {
		t.Fatal("force without typing `paksa` should give 400")
	}
	if strings.Contains(o.Calls(), "[sys][drive]") {
		t.Fatalf("there must be no call yet: %q", o.Calls())
	}
	code, body := o.Post("/api/sys/drive", `{"action":"unmount","id":"disk5s1"}`)
	if code != 202 {
		t.Fatalf("unmount: %d %s", code, body)
	}
	o.WaitJob(testenv.JobID(t, body))
	code, body = o.Post("/api/sys/drive", `{"action":"eject","id":"disk5s1","force":true,"confirm":"paksa"}`)
	if code != 202 {
		t.Fatalf("eject paksa: %d %s", code, body)
	}
	o.WaitJob(testenv.JobID(t, body))
	c := o.Calls()
	if !strings.Contains(c, "[sys][drive][unmount][disk5s1] ") || !strings.Contains(c, "[sys][drive][eject][disk5s1][--force]") {
		t.Fatalf("wrong arguments: %q", c)
	}
}
