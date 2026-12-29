// Package version is the release that is running. scripts/version.sh fills it in at build time (Makefile and install.sh); without that it is "dev".
package version

import "os"

var (
	Version = "dev" // output of git describe: v0.2.0, or v0.2.0-3-g1ef14f4 three commits later
	Commit  = ""
)

// Built is when this binary was built, or unpacked when it came with a release (unix seconds, 0 = unknown): the time of its file when the process starts,
// because a newer version can replace the file while this process runs. It is not baked in: on a Mac without a signing certificate the disk permissions of macOS
// are tied to the content of the binary, so building the same code again must give the same binary.
var Built = func() int64 {
	p, err := os.Executable()
	if err != nil {
		return 0
	}
	fi, err := os.Stat(p)
	if err != nil {
		return 0
	}
	return fi.ModTime().Unix()
}()

func init() {
	if Version == "" {
		Version = "dev"
	}
}
