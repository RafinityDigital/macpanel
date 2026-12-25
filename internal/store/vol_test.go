package store

import (
	"database/sql"
	"path/filepath"
	"testing"
)

func TestVolSeriesAveragesPerBucketAndReportsTheLastSample(t *testing.T) {
	st := newTestStore(t)
	st.AddVols(1000, []VolPoint{{Mount: "/Volumes/B", Name: "Beta", Kind: "external", Total: 1000, Used: 100}, {Mount: "/Volumes/A", Name: "alfa", Kind: "external", Total: 200, Used: 100}})
	st.AddVols(1010, []VolPoint{{Mount: "/Volumes/B", Name: "Beta", Kind: "external", Total: 1000, Used: 300}})
	st.AddVols(1700, []VolPoint{{Mount: "/Volumes/B", Name: "Beta baru", Kind: "external", Total: 1000, Used: 500}})
	st.AddVols(1700, []VolPoint{{Mount: "/Volumes/Z", Total: 0, Used: 0}, {Mount: "/Volumes/Y", Total: 10, Used: 11}, {Mount: "", Total: 10, Used: 1}}) // unmeasured, impossible, no mount
	got := st.VolSeriesAll(0, 600)
	if len(got) != 2 || got[0].Name != "alfa" || got[1].Mount != "/Volumes/B" {
		t.Fatalf("should be sorted by name (case-insensitive) with valid disks only: %+v", got)
	}
	b := got[1]
	if b.Name != "Beta baru" || b.LastT != 1700 || b.Used != 500 || b.Total != 1000 {
		t.Fatalf("last sample: %+v", b)
	}
	if len(b.Points) != 2 || b.Points[0] != [2]float64{600, 20} || b.Points[1] != [2]float64{1200, 50} {
		t.Fatalf("buckets: %v", b.Points)
	}
	if a := got[0]; len(a.Points) != 1 || a.Points[0][1] != 50 {
		t.Fatalf("alfa: %+v", a)
	}
	if only := st.VolSeriesAll(1500, 600); len(only) != 1 || only[0].Mount != "/Volumes/B" || len(only[0].Points) != 1 {
		t.Fatalf("time limit: %+v", only)
	}
	st.PruneVols(1600)
	if left := st.VolSeriesAll(0, 600); len(left) != 1 || len(left[0].Points) != 1 {
		t.Fatalf("after pruning: %+v", left)
	}
	if empty := newTestStore(t).VolSeriesAll(0, 600); empty == nil || len(empty) != 0 {
		t.Fatalf("empty should be [] and not nil: %#v", empty)
	}
}

func TestHWLoadAndDiskActivityRoundTrip(t *testing.T) {
	st := newTestStore(t)
	f := func(v float64) *float64 { return &v }
	st.AddHW(1000, HWPoint{CPU: f(50), GPUUse: f(40), ECPU: f(30), PCPU: f(10), DiskR: f(2000), DiskW: f(4000), Src: "macmon"})
	st.AddHW(1010, HWPoint{CPU: f(52), GPUUse: f(60), Src: "macmon"}) // partly unreadable: NULL, not 0
	hs := st.HWSeries(0, 600)
	want := map[string]float64{"gpu_use": 50, "ecpu": 30, "pcpu": 10, "disk_read": 2000, "disk_write": 4000}
	for k, v := range want {
		if p := hs.Series[k]; len(p) != 1 || p[0][1] != v {
			t.Fatalf("%s: %v (should be %v; an unreadable value must not lower the average)", k, p, v)
		}
	}
	if hs.Peak["gpu_use"] != 60 || hs.Peak["disk_write"] != 4000 {
		t.Fatalf("peak: %v", hs.Peak)
	}
}

// An old database (hw table without the new columns) must still open and accept new samples right away.
func TestOldHWTableGetsTheNewColumnsOnOpen(t *testing.T) {
	p := filepath.Join(t.TempDir(), "panel.db")
	db, err := sql.Open("sqlite", p)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(hwSchema + "INSERT INTO hw(t,cpu,src) VALUES(900,41,'macmon');"); err != nil {
		t.Fatal(err)
	}
	_ = db.Close()
	for i := 0; i < 2; i++ { // open twice: the migration must be safe to repeat
		st, err := OpenStore(p)
		if err != nil {
			t.Fatalf("open no. %d: %v", i+1, err)
		}
		v := 33.0
		st.AddHW(1000+int64(i), HWPoint{GPUUse: &v, PowCPU: &v, Src: "macmon"})
		hs := st.HWSeries(0, 600)
		if len(hs.Series["gpu_use"]) != 1 || len(hs.Series["pow_cpu"]) != 1 || len(hs.Series["cpu"]) != 1 || hs.Series["cpu"][0][1] != 41 {
			t.Fatalf("open no. %d: %v", i+1, hs.Series)
		}
		_ = st.DB.Close()
	}
}

// Power per component: two decimals (CPU is often below 1 W), an unreadable value is NULL, the peak has two decimals as well.
func TestHWComponentPowerRoundTrip(t *testing.T) {
	st := newTestStore(t)
	f := func(v float64) *float64 { return &v }
	st.AddHW(1000, HWPoint{Power: f(8.1), PowCPU: f(0.695), PowGPU: f(0.064), PowANE: f(0), PowRAM: f(0.178), Src: "macmon"})
	st.AddHW(1010, HWPoint{Power: f(9), PowCPU: f(1.305), Src: "macmon"})
	hs := st.HWSeries(0, 600)
	want := map[string]float64{"pow_cpu": 1, "pow_gpu": 0.06, "pow_ane": 0, "pow_ram": 0.18, "power": 8.6}
	for k, v := range want {
		if p := hs.Series[k]; len(p) != 1 || p[0][1] != v {
			t.Fatalf("%s: %v (should be %v)", k, p, v)
		}
	}
	if hs.Peak["pow_cpu"] != 1.31 {
		t.Fatalf("CPU peak: %v", hs.Peak["pow_cpu"])
	}
}
