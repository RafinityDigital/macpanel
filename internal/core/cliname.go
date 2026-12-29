package core

import (
	"os"
	"path/filepath"
	"strings"
)

// CLI is the program that belongs to the panel folder root. After a `git pull` with `make build` its link is not there yet: `setup upgrade` makes it. Until then
// the old name runs the same program.
func CLI(root string) string {
	scripts := filepath.Join(root, "server/scripts")
	bin, old := filepath.Join(scripts, "macpanel"), filepath.Join(scripts, "lab")
	if _, err := os.Stat(bin); err != nil {
		if _, err := os.Stat(old); err == nil {
			return old
		}
	}
	return bin
}

// cliNames: what the CLI puts in front of a refusal ("macpanel: situs tidak ada"). It called itself lab before 1.10.0, and the jobs of that time are still in
// the history.
var cliNames = []string{"macpanel:", "lab:"}

// CutName returns a refusal without the name of the program, and whether the text started with it.
func CutName(out string) (string, bool) {
	out = strings.TrimSpace(out)
	for _, n := range cliNames {
		if why, ok := strings.CutPrefix(out, n); ok {
			return strings.TrimSpace(why), true
		}
	}
	return out, false
}

// LastRefusal returns the last refusal in the output, from its line to the end and without the name; without one, all of the output.
func LastRefusal(out string) string {
	lines := strings.Split(strings.TrimSpace(out), "\n")
	for i := len(lines) - 1; i >= 0; i-- {
		if why, ok := CutName(strings.Join(lines[i:], "\n")); ok {
			return why
		}
	}
	return strings.Join(lines, "\n")
}
