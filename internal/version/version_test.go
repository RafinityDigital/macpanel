package version

import (
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

type here struct{}

// `go build -ldflags -X` stays silent when a variable name is wrong, and then every binary says "dev". So the names in the script are checked against
// this package.
func TestTheBuildScriptFillsTheseVariables(t *testing.T) {
	script, err := os.ReadFile("../../scripts/version.sh")
	if err != nil {
		t.Fatal(err)
	}
	repo := filepath.Join(t.TempDir(), "repo")
	if err := os.MkdirAll(filepath.Join(repo, "scripts"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(repo, "scripts/version.sh"), script, 0o600); err != nil {
		t.Fatal(err)
	}
	run := func(name string, args ...string) string {
		c := exec.Command(name, args...)
		c.Dir = t.TempDir() // the script finds the repo from its own location, not from the caller's folder
		c.Env = append(os.Environ(), "GIT_CONFIG_GLOBAL=/dev/null", "GIT_CONFIG_SYSTEM=/dev/null", "GIT_CEILING_DIRECTORIES="+filepath.Dir(repo))
		b, err := c.CombinedOutput()
		if err != nil {
			t.Fatalf("%s %v: %v %s", name, args, err, b)
		}
		return strings.TrimSpace(string(b))
	}
	git := func(args ...string) string {
		return run("git", append([]string{"-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"}, args...)...)
	}
	flags := func() string { return run("bash", filepath.Join(repo, "scripts/version.sh")) }
	want := func(v string) string {
		pkg := reflect.TypeFor[here]().PkgPath()
		return "-X " + pkg + ".Version=" + v + " -X " + pkg + ".Commit=" + git("rev-parse", "--short", "HEAD")
	}
	if got := flags(); got != "" {
		t.Fatalf("without git (a zip archive) the binary must still say dev: %q", got)
	}
	git("init", "-q")
	git("add", ".")
	git("commit", "-qm", "one")
	if got := flags(); got != want(git("rev-parse", "--short", "HEAD")) {
		t.Fatalf("no release tag yet: %q", got)
	}
	git("tag", "-a", "v1.2.3", "-m", "release")
	if got := flags(); got != want("v1.2.3") {
		t.Fatalf("exactly on the tag: %q", got)
	}
	git("commit", "-q", "--allow-empty", "-m", "two")
	git("tag", "queue-something") // a work tag that is closer is not a release
	next := "v1.2.3-1-g" + git("rev-parse", "--short", "HEAD")
	if got := flags(); got != want(next) {
		t.Fatalf("one commit after the tag: %q", got)
	}
	if err := os.WriteFile(filepath.Join(repo, "scripts/version.sh"), append(script, '#', '\n'), 0o600); err != nil {
		t.Fatal(err)
	}
	if got := flags(); got != want(next+"-dirty") {
		t.Fatalf("with uncommitted changes: %q", got)
	}
}

func TestABuildWithoutAVersionSaysDev(t *testing.T) {
	if Version != "dev" || Commit != "" {
		t.Fatalf("%q %q", Version, Commit)
	}
	if Built < 1_700_000_000 {
		t.Fatalf("build time %d", Built)
	}
}

// Both ways to build the panel must pass the version; one that forgets it gives users a panel that says "dev".
func TestEveryBuildOfThePanelCarriesTheVersion(t *testing.T) {
	for _, f := range []string{"../../Makefile", "../../scripts/build.sh"} {
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		n := 0
		for _, line := range strings.Split(string(b), "\n") {
			if i := strings.Index(line, " -o panel "); i >= 0 {
				n++
				if !strings.Contains(line[:i], `-ldflags "$`) || !strings.Contains(line[:i], "scripts/version.sh)") {
					t.Errorf("%s builds the panel without a version: %s", f, line)
				}
			}
		}
		if n == 0 {
			t.Errorf("%s no longer builds the panel: update this test", f)
		}
	}
}
