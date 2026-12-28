package deploy

import (
	"context"
	"encoding/json"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"slices"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Repo: a git repository on this Mac and what of it exists nowhere else (cli/labcli/repos.py).
type Repo struct {
	Path    string `json:"path"`
	Remote  string `json:"remote"` // host/path; "" = no other place
	Branch  string `json:"branch"`
	Commits int    `json:"commits"` // on no remote branch
	Oldest  int64  `json:"oldest"`
	Dirty   int    `json:"dirty"`
	Stash   int    `json:"stash"`
	Sent    int64  `json:"sent"`
	Unread  bool   `json:"unread"`
	Muted   bool   `json:"muted"`
}

type repoList struct {
	At    int64    `json:"at"`
	Repos []Repo   `json:"repos"`
	Roots []string `json:"roots"`
}

var repoPathRE = regexp.MustCompile(`^~?/[^\x00-\x1f\x7f]{1,400}$`)

const (
	repoEvery = 6 * time.Hour
	repoFirst = 4 * time.Minute // after the panel started: the start has enough to do
	repoLimit = 5 * time.Minute
	// RepoWait: how long a commit may wait before it is mentioned. Work of this week is not a problem.
	RepoWait = 7 * 24 * time.Hour
)

// Repos: GET /api/repos; ?fresh=1 looks again. Only local, no network.
func Repos(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	act := "list"
	if r.URL.Query().Get("fresh") == "1" {
		act = "scan"
	}
	l := repoList{}
	if _, ok := a.LabData([]string{"repos", act}, repoLimit/3, &l); !ok { // shorter than the write timeout of the server
		core.WriteError(w, 502, "gagal memeriksa repo git")
		return
	}
	if l.Repos == nil {
		l.Repos = []Repo{}
	}
	if l.Roots == nil {
		l.Roots = []string{}
	}
	core.WriteJSON(w, 200, l)
}

// RepoMute: POST /api/repos/mute {path, on}. A repository that is left alone on purpose is not mentioned anymore.
func RepoMute(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Path string
		On   bool
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !repoPathRE.MatchString(in.Path) {
		core.WriteError(w, 400, "nama folder tidak valid")
		return
	}
	if in.On {
		a.Record(w, ss, a.ClientIP(r), "repo_mute", in.Path, a.Mutate([]string{"repos", "mute", in.Path}, ""))
	} else {
		a.Record(w, ss, a.ClientIP(r), "repo_unmute", in.Path, a.Mutate([]string{"repos", "unmute", in.Path}, ""))
	}
}

// ReposWaiting: the names of the repositories with commits that have waited too long, from the stored result, and the age of the oldest one in days.
func ReposWaiting(a *core.App) ([]string, int64) {
	var st struct {
		Repos []Repo
		Muted []string
	}
	b, err := os.ReadFile(filepath.Join(a.Home, ".config/macminiops/repos.json"))
	if err != nil || json.Unmarshal(b, &st) != nil {
		return nil, 0
	}
	var names []string
	var days int64
	for _, x := range st.Repos {
		age := a.Now().Unix() - x.Oldest
		if x.Remote == "" || x.Commits < 1 || x.Oldest <= 0 || age < int64(RepoWait/time.Second) || slices.Contains(st.Muted, x.Path) {
			continue
		}
		names, days = append(names, path.Base(x.Path)), max(days, age/86400)
	}
	return names, days
}

// RunRepos looks at the repositories a few times a day.
func RunRepos(ctx context.Context, a *core.App) {
	wait := repoFirst
	for {
		select {
		case <-ctx.Done():
			return
		case <-time.After(wait):
		}
		wait = repoEvery
		a.RunLabTimeout([]string{"repos", "scan"}, "", repoLimit)
	}
}
