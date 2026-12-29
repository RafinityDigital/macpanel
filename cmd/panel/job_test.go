package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestRunJobRunsOnlyKnownJobsAndKeepsTheExitCode(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "server/scripts")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	put := func(name, body string) {
		if err := os.WriteFile(filepath.Join(dir, name), []byte("#!/bin/bash\n"+body), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	out := filepath.Join(root, "out")
	put("backup.sh", "echo \"${BACKUP_ON_MOUNT:-jadwal}\" >> '"+out+"'\nexit 4\n")
	put("macpanel", "echo \"$*\" >> '"+out+"'\n")
	if got := runJob(root, "backup"); got != 4 {
		t.Fatalf("the exit code of backup.sh should be passed on, got %d", got)
	}
	t.Setenv("BACKUP_ON_MOUNT", "1")
	runJob(root, "backup-mount")
	for _, j := range []string{"backup-catchup", "auto-update"} {
		if got := runJob(root, j); got != 0 {
			t.Fatalf("%s: %d", j, got)
		}
	}
	for _, j := range []string{"", "../backup", "backup.sh", "backup; id"} {
		if got := runJob(root, j); got != 2 {
			t.Fatalf("%q should be rejected, got %d", j, got)
		}
	}
	b, _ := os.ReadFile(out)
	if want := "jadwal\n1\nbackup catchup\nupdate auto tick\n"; string(b) != want {
		t.Fatalf("what was run: %q", b)
	}
}
