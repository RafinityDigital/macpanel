package server_test

import (
	"encoding/json"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

type volRow struct {
	Mount, Name string
	Points      [][2]float64
	Mounted     bool
	Total, Used uint64
	LastT       int64 `json:"last_t"`
}

func volsOf(t *testing.T, o interface{ GetJSON(string) (int, string) }) map[string]volRow {
	t.Helper()
	code, body := o.GetJSON("/api/metrics?range=1h")
	var out struct {
		Vols *[]volRow `json:"vols"`
	}
	if code != 200 || json.Unmarshal([]byte(body), &out) != nil || out.Vols == nil {
		t.Fatalf("metrics: %d %s", code, body)
	}
	m := map[string]volRow{}
	for _, v := range *out.Vols {
		m[v.Mount] = v
	}
	return m
}

// Extra disks: a mounted one appears even when it has no samples yet, samples are recorded without the main disk, and a disk that was unplugged stays visible
// (mounted=false) as long as it has history.
func TestMetricsReportExtraDisksWithHistoryAndUnpluggedOnes(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	m := volsOf(t, o)
	hdd, ok := m["/Volumes/HDD - RA"]
	if len(m) != 1 || !ok || !hdd.Mounted || len(hdd.Points) != 0 || hdd.Total != 500 || hdd.Used != 66 {
		t.Fatalf("before there are samples: %+v", m)
	}
	now := o.App.Now()
	system.SampleVolumes(o.App, now)
	o.App.Store.AddVols(now.Unix()-600, []store.VolPoint{{Mount: "/Volumes/Lama", Name: "Lama", Kind: "external", Total: 100, Used: 40}})
	m = volsOf(t, o)
	if _, main := m[system.DataMount]; main || len(m) != 2 {
		t.Fatalf("the main disk must not be included, should be 2 disks: %+v", m)
	}
	if h := m["/Volumes/HDD - RA"]; !h.Mounted || len(h.Points) != 1 || h.Points[0][1] != 13.2 || h.LastT != now.Unix() {
		t.Fatalf("mounted + history: %+v", h)
	}
	if l := m["/Volumes/Lama"]; l.Mounted || len(l.Points) != 1 || l.Points[0][1] != 40 || l.Name != "Lama" {
		t.Fatalf("unplugged: %+v", l)
	}
}
