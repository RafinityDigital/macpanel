package core

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// Test copies: a site of its own for one Git branch of another site, its parent. `macpanel preview` makes them and is the only writer of the record that is read
// here (cli/labcli/preview.py). It is read for every decision that depends on it, because a copy may be made or removed in Terminal as well.

// Copy is one test copy as it is recorded.
type Copy struct {
	Parent  string `json:"parent"`
	Branch  string `json:"branch"`
	State   string `json:"state"` // creating, ok, updating, failed, stuck, removing
	Data    string `json:"data"`  // copy = the data of the parent, empty = started without
	Uploads bool   `json:"uploads"`
	Commit  string `json:"commit"`
	Created int64  `json:"created"`
	Updated int64  `json:"updated"`
	Pushed  int64  `json:"pushed"`
	Kept    int64  `json:"kept"`
}

// RealData: this copy holds what the visitors of its parent entered or uploaded. A site without a database is recorded as empty, also when its files came along.
// An unknown value counts as real.
func (c Copy) RealData() bool { return c.Data != "empty" || c.Uploads }

// Copies is the whole record.
type Copies struct {
	Limits struct {
		RemindDays int64 `json:"remind_days"`
	} `json:"limits"`
	Sites map[string]struct {
		Auto *bool `json:"auto"`
	} `json:"sites"`
	By map[string]Copy `json:"copies"`
}

// Auto: whether a push updates the copies of this site. On until it is turned off.
func (c Copies) Auto(site string) bool {
	v := c.Sites[site].Auto
	return v == nil || *v
}

// RemindDays: a copy that nobody opens or pushes to for this long is mentioned.
func (c Copies) RemindDays() int64 {
	if c.Limits.RemindDays > 0 {
		return c.Limits.RemindDays
	}
	return 14
}

// Of: the names of the copies of a site, sorted.
func (c Copies) Of(site string) []string {
	out := []string{}
	for name, x := range c.By {
		if x.Parent == site {
			out = append(out, name)
		}
	}
	slices.Sort(out)
	return out
}

// Copies reads the record. false: it is there, but it cannot be read, so nothing is known. A value of the wrong kind is left out and the rest stays.
func (a *App) Copies() (Copies, bool) {
	b, err := os.ReadFile(filepath.Join(a.Root, "server/preview/preview.json"))
	if os.IsNotExist(err) {
		return Copies{}, true
	}
	var l Lenient[Copies]
	if err != nil || json.Unmarshal(b, &l) != nil {
		return Copies{}, false
	}
	for name := range l.V.By {
		if !SiteRE.MatchString(name) || ProtectedSites[name] {
			delete(l.V.By, name)
		}
	}
	return l.V, true
}

// copySocket is in the config of every PHP copy: its own closed PHP, not the one that all sites share.
const copySocket = "/macpanel-preview/"

// isCopy: known is false when that cannot be told now.
func (a *App) isCopy(name string) (yes, known bool) {
	all, ok := a.Copies()
	if _, yes := all.By[name]; yes {
		return true, true
	}
	conf, _ := a.SiteConf(name)
	if b, err := os.ReadFile(conf); err == nil && strings.Contains(string(b), copySocket) {
		return true, true
	}
	return false, ok
}

// NotForCopy closes a route for test copies, and answers the request itself when it returns false. A copy runs closed off from the internet, with emptied keys and
// the data of real people. What these routes do would take it out of there: they write a config with the shared PHP, or run its code outside.
func (a *App) NotForCopy(w http.ResponseWriter, name string) bool {
	switch yes, known := a.isCopy(name); {
	case yes:
		WriteError(w, 409, "ini tidak tersedia untuk salinan uji")
	case !known:
		WriteError(w, 409, "catatan salinan uji tidak terbaca, jadi tidak ada yang diubah")
	default:
		return true
	}
	return false
}

// NameFree refuses a new site with the name of a copy, also of one that is only half removed: removing that copy would take the folder of the new site along, and
// the operators of its parent would get into it.
func (a *App) NameFree(w http.ResponseWriter, name string) bool {
	all, _ := a.Copies()
	if _, taken := all.By[name]; taken {
		WriteError(w, 409, "nama itu dipakai sebuah salinan uji")
		return false
	}
	return true
}

// copyAccess: a limited account with the right to copies gets those of its sites as well, and only through that site. The name of a copy itself in its access counts
// for nothing.
func (a *App) copyAccess(ss *store.Session) {
	all, _ := a.Copies()
	own := slices.DeleteFunc(slices.Clone(ss.Access.Sites), func(n string) bool { _, copied := all.By[n]; return copied })
	mine := slices.Clone(own)
	if ss.Can(store.RightCopies) {
		for _, site := range own {
			mine = append(mine, all.Of(site)...)
		}
	}
	ss.Access.Sites = mine
}

// CopyPush is the action of a job that a push started for a copy: "webhook_preview <copy> <commit>".
const CopyPush = "webhook_preview"

// What a push told about a copy, for the page of its parent. The names of the settings:
func copyGoneKey(name string) string  { return "preview_gone:" + name }
func otherRepoKey(site string) string { return "preview_repo:" + site }

// CopyGone: its branch was deleted at the Git server.
func (a *App) CopyGone(name string) bool { return a.Store.Setting(copyGoneKey(name), "") != "" }

func (a *App) SetCopyGone(name string, gone bool) { a.note(copyGoneKey(name), gone, "1") }

// OtherRepo: the last push came from this repository, which is not the one of the site. "" = nothing is wrong.
func (a *App) OtherRepo(site string) string { return a.Store.Setting(otherRepoKey(site), "") }

func (a *App) SetOtherRepo(site, repo string) { a.note(otherRepoKey(site), repo != "", repo) }

// note writes only what changes: these are read and set at every push.
func (a *App) note(key string, on bool, v string) {
	if !on {
		v = ""
	}
	if a.Store.Setting(key, "") != v {
		_ = a.Store.SetSetting(key, v)
	}
}
