package store

import (
	"fmt"
	"path/filepath"
	"sync"
	"testing"
)

func TestPanelVersions(t *testing.T) {
	st, err := OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	do := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	show := func() string {
		rows, err := st.PanelVersions()
		do(err)
		s := ""
		for _, r := range rows {
			s += fmt.Sprintf("%d %s %s %d|", r.At, r.Version, r.Result, r.Run)
		}
		return s
	}
	do(st.SeedPanelVersions(nil))
	do(st.SeedPanelVersions([]PanelVersion{{At: 1, Version: "v1", Commit: "a"}}))
	do(st.SeedPanelVersions([]PanelVersion{{At: 2, Version: "v0", Commit: "a"}}))
	var wg sync.WaitGroup
	for range 20 {
		wg.Go(func() {
			_ = st.AddPanelVersion(PanelVersion{At: 5, Version: "v2", Commit: "b"})
			_ = st.AddFailedUpdate(PanelVersion{At: 6, Version: "v3", From: "v2", Result: UpdateCut, Run: 4})
		})
	}
	wg.Wait()
	if got := show(); got != "1 v1 ok 0|5 v2 ok 0|6 v3 cut 4|" {
		t.Fatal(got)
	}
	do(st.AddPanelVersion(PanelVersion{At: 3, Version: "v2", Commit: "c"})) // another commit, and a clock that was set back
	do(st.AddFailedUpdate(PanelVersion{At: 7, Version: "v3", From: "v2", Result: "failed", Run: 4}))
	do(st.AddFailedUpdate(PanelVersion{At: 8, Version: "v3", From: "v2", Result: UpdateCut, Run: 4}))
	do(st.ForgetCutUpdate(4))
	do(st.AddFailedUpdate(PanelVersion{At: 9, Version: "v3", From: "v2", Result: UpdateCut, Run: 9}))
	do(st.ForgetCutUpdate(9))
	do(st.ForgetCutUpdate(0))
	if got := show(); got != "1 v1 ok 0|5 v2 ok 0|7 v3 failed 4|3 v2 ok 0|" {
		t.Fatal(got)
	}
	for i := range maxInstalls + 50 {
		do(st.AddPanelVersion(PanelVersion{At: int64(i), Version: fmt.Sprint("n", i)}))
	}
	if rows, _ := st.PanelVersions(); len(rows) != maxInstalls || rows[len(rows)-1].Version != fmt.Sprint("n", maxInstalls+49) {
		t.Fatal(len(rows))
	}
}
