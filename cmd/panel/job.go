package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// jobArgv: the closed list of scheduled jobs that a LaunchAgent runs through the panel binary. nil = unknown.
//
// macOS judges the permission to read an external disk by the program that launchd runs. /bin/bash and python do not have that permission and are refused
// without a prompt, while the user has already allowed the panel. So a schedule that touches the backup location runs as a child process of the panel.
func jobArgv(root, name string) []string {
	scripts := filepath.Join(root, "server/scripts")
	switch name {
	case "backup", "backup-mount":
		return []string{"/bin/bash", filepath.Join(scripts, "backup.sh")}
	case "backup-catchup":
		return []string{core.CLI(root), "backup", "catchup"}
	case "auto-update":
		return []string{core.CLI(root), "update", "auto", "tick"}
	}
	return nil
}

// runJob runs one job and returns its exit code. A child process, not exec: replacing the binary would drop that permission.
func runJob(root, name string) int {
	argv := jobArgv(root, name)
	if argv == nil {
		fmt.Fprintln(os.Stderr, "panel:", tr("pekerjaan tidak dikenal:", "unknown job:"), name)
		return 2
	}
	c := exec.Command(argv[0], argv[1:]...)
	c.Stdin, c.Stdout, c.Stderr = nil, os.Stdout, os.Stderr
	err := c.Run()
	var ee *exec.ExitError
	if errors.As(err, &ee) {
		if ee.ExitCode() < 0 { // stopped by a signal
			return 1
		}
		return ee.ExitCode()
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "panel:", err)
		return 1
	}
	return 0
}
