package overview_test

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/tasks"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A failed cron job reaches the bell, survives a panel that cannot look for a while, and disappears when the job works again.
func TestAFailedCronJobIsAnAlertUntilItWorksAgain(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	exit, runs, broken := "1", 1, false
	tasks.SetFetch(o.App, func() ([]tasks.Health, bool) {
		return []tasks.Health{{Kind: "job", Name: "night", State: "terjadwal", Exit: exit, Runs: runs}}, !broken
	})
	find := func() *overview.Alert {
		o.Advance(overview.AlertsTTL + time.Second)
		tasks.Sample(o.App)
		l, _ := overview.CurrentAlerts(o.App)
		for i := range l {
			if l[i].ID == "task-job-night" {
				return &l[i]
			}
		}
		return nil
	}
	a := find()
	if a == nil || a.Level != "bad" || a.Code != "task.cron" || a.Args["code"] != "1" || a.Link != "#/tugas/job" {
		t.Fatalf("%+v", a)
	}
	broken = true
	o.Advance(time.Hour)
	if find() == nil {
		t.Error("the alert disappeared because the panel could not look")
	}
	broken, exit, runs = false, "0", 2
	if a := find(); a != nil {
		t.Errorf("the job works again: %+v", a)
	}
}
