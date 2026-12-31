package core

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
)

// Isolated sites: each runs in a closed box of its own, so that whoever breaks into one gets no further. `macpanel isolate` builds the box and is the only writer
// of the record that is read here (cli/labcli/isolaterec.py). It is read for every decision that depends on it, because Terminal can change it as well.

// BoxSockets is the folder with the PHP sockets of isolated sites, one folder per site (RUN in cli/labcli/isolatebox.py).
const BoxSockets = "/opt/homebrew/var/run/macpanel-site/"

// BoxKinds: what the owner can allow a site on top of its box (KINDS in cli/labcli/isolaterec.py).
var BoxKinds = []string{"read", "write", "port"}

const boxVersion = 1 // VERSION in cli/labcli/isolaterec.py

type boxRecord struct {
	Version int `json:"version"`
	Sites   map[string]struct {
		On         *bool `json:"on"`
		TrialUntil int64 `json:"trial_until"`
		Allow      []struct {
			Kind string  `json:"kind"`
			What *string `json:"what"`
		} `json:"allow"`
	} `json:"sites"`
}

// Isolated returns the sites that are isolated, with the time their trial ends (0 = no trial). false: the record is there but damaged, so nothing is known, and
// nobody may take that for "not isolated".
func (a *App) Isolated() (map[string]int64, bool) {
	out := map[string]int64{}
	b, err := os.ReadFile(filepath.Join(a.Root, "server/isolate/isolate.json"))
	if os.IsNotExist(err) {
		return out, true
	}
	var d boxRecord
	if err != nil || json.Unmarshal(b, &d) != nil || d.Version != boxVersion || d.Sites == nil {
		return nil, false
	}
	for name, s := range d.Sites {
		if !SiteRE.MatchString(name) || s.On == nil {
			return nil, false
		}
		for _, x := range s.Allow {
			if !slices.Contains(BoxKinds, x.Kind) || x.What == nil {
				return nil, false
			}
		}
		if *s.On {
			out[name] = s.TrialUntil
		}
	}
	return out, true
}

// BoxLog is the PHP log of an isolated site. Nobody else writes to it.
func (a *App) BoxLog(name string) string {
	return filepath.Join(a.Root, "server/isolate", name, "log/php.log")
}
