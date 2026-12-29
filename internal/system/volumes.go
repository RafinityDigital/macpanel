package system

import (
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Volume: one mounted disk/volume, in the same form as the output of `macpanel sys volumes` (one source for the Mounted disks card, Overview and Monitor, so that
// their numbers always match).
type Volume struct {
	Name      string `json:"name"`
	Mount     string `json:"mount"`
	Device    string `json:"device"`
	FS        string `json:"fs"`
	Kind      string `json:"kind"` // internal | external | network | image
	Bus       string `json:"bus"`
	SSD       *bool  `json:"ssd"`
	Removable bool   `json:"removable"`
	ReadOnly  bool   `json:"readonly"`
	Smart     string `json:"smart"` // Verified | Failing | Not Supported | "" (unknown)
	Total     uint64 `json:"total"`
	Free      uint64 `json:"free"`
	Used      uint64 `json:"used"`
}

const volumesTTL = 60 * time.Second

// volCache keeps the last result; a failed read does not remove the old result (disks do not suddenly "disappear" from the screen).
type volCache struct {
	mu   sync.Mutex
	at   time.Time
	ok   time.Time // when this list was really read
	vols []Volume
}

// get returns the cached result while it is fresh; otherwise it calls fetch. A failed fetch keeps the old result.
func (c *volCache) get(now time.Time, fetch func() ([]Volume, bool)) []Volume {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.vols != nil && now.Sub(c.at) < volumesTTL {
		return c.vols
	}
	if v, ok := fetch(); ok {
		c.vols, c.at, c.ok = v, now, now
	} else if c.vols != nil {
		c.at = now.Add(-volumesTTL + 10*time.Second) // try again in 10 seconds, not on every request
	}
	return c.vols
}

func fetchVolumes(a *core.App) ([]Volume, bool) {
	res := a.RunLabTimeout([]string{"sys", "volumes"}, "", 20*time.Second)
	var out struct {
		Volumes []Volume `json:"volumes"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &out) {
		return nil, false
	}
	if out.Volumes == nil {
		out.Volumes = []Volume{}
	}
	for i := range out.Volumes { // values from outside are limited to a closed list
		switch out.Volumes[i].Smart {
		case "Verified", "Failing", "Not Supported":
		default:
			out.Volumes[i].Smart = ""
		}
	}
	return out.Volumes, true
}

// reset makes the next request read again (e.g. after a disk was mounted or unmounted from the panel).
func (c *volCache) reset() {
	c.mu.Lock()
	c.at = time.Time{} // the old result is kept: when reading again fails, the screen is not empty
	c.mu.Unlock()
}

// peek: the last result without reading again.
func (c *volCache) peek() []Volume {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.vols
}

func (c *volCache) read() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.ok
}

type volHolder struct{ c volCache }

// VolumesRead: when the disk list was last really read (zero = never since the panel started).
func VolumesRead(a *core.App) time.Time { return core.Local[volHolder](a, "volumes").c.read() }

func forgetVolumes(a *core.App) { core.Local[volHolder](a, "volumes").c.reset() }

func volumesInfo(a *core.App) []Volume {
	return core.Local[volHolder](a, "volumes").c.get(a.Now(), func() ([]Volume, bool) { return fetchVolumes(a) })
}
