package overview

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/system"
)

func volAlerts(vs ...system.Volume) map[string]Alert {
	si := &system.SystemInfo{DiskTotal: 100, DiskFree: 90, Mem: 10, Volumes: vs}
	m := map[string]Alert{}
	for _, a := range ComputeAlerts(si, nil, nil, time.Unix(2_000_000_000, 0), true) {
		m[a.ID] = a
	}
	return m
}

func vol(name string, usedPct uint64, mut ...func(*system.Volume)) system.Volume {
	v := system.Volume{Name: name, Mount: "/Volumes/" + name, Kind: "external", Total: 1000e9, Used: usedPct * 10e9, Free: (100 - usedPct) * 10e9}
	for _, f := range mut {
		f(&v)
	}
	return v
}

func TestExtraDiskAlertsAtNinetyAndNinetyFivePercent(t *testing.T) {
	m := volAlerts(vol("a", 89), vol("b", 90), vol("c", 94), vol("d", 95), vol("e", 100))
	if _, ok := m["vol-/Volumes/a"]; ok {
		t.Fatal("89% belum perlu peringatan")
	}
	for id, lvl := range map[string]string{"vol-/Volumes/b": "warn", "vol-/Volumes/c": "warn", "vol-/Volumes/d": "bad", "vol-/Volumes/e": "bad"} {
		if a, ok := m[id]; !ok || a.Level != lvl || a.Code != "vol.full" || a.Link != "#/pantau" {
			t.Fatalf("%s: %+v (seharusnya %s)", id, a, lvl)
		}
	}
	if a := m["vol-/Volumes/d"]; a.Args["name"] != "d" || a.Args["used"] != "95" || a.Args["free"] != "50.0" {
		t.Fatalf("argumen: %+v", a.Args)
	}
}

func TestExtraDiskAlertSkipsMainDiskImagesReadOnlyAndUnmeasured(t *testing.T) {
	m := volAlerts(
		vol("utama", 99, func(v *system.Volume) { v.Mount = system.DataMount }),
		vol("img", 99, func(v *system.Volume) { v.Kind = "image" }),
		vol("ro", 99, func(v *system.Volume) { v.ReadOnly = true }),
		vol("nol", 0, func(v *system.Volume) { v.Total, v.Used = 0, 0 }),
	)
	for id := range m {
		if len(id) > 4 && id[:4] == "vol-" {
			t.Fatalf("tidak boleh ada peringatan disk tambahan: %s", id)
		}
	}
}

func TestFailingSmartIsCriticalOnAnyDiskIncludingTheMainOne(t *testing.T) {
	m := volAlerts(
		vol("utama", 10, func(v *system.Volume) { v.Mount, v.Smart = system.DataMount, "Failing" }),
		vol("usb", 10, func(v *system.Volume) { v.Smart = "Failing" }),
		vol("sehat", 10, func(v *system.Volume) { v.Smart = "Verified" }),
		vol("bisu", 10, func(v *system.Volume) { v.Smart = "Not Supported" }),
	)
	for _, id := range []string{"smart-" + system.DataMount, "smart-/Volumes/usb"} {
		if a, ok := m[id]; !ok || a.Level != "bad" || a.Code != "vol.smart" || a.Args["name"] == "" {
			t.Fatalf("%s: %+v", id, a)
		}
	}
	for id := range m {
		if id == "smart-/Volumes/sehat" || id == "smart-/Volumes/bisu" {
			t.Fatalf("disk sehat atau tanpa SMART tidak boleh diperingatkan: %s", id)
		}
	}
}

func goneAlerts(now time.Time, vs []system.Volume, seen ...SeenVolume) map[string]Alert {
	si := &system.SystemInfo{DiskTotal: 100, DiskFree: 90, Mem: 10, Volumes: vs}
	m := map[string]Alert{}
	for _, a := range ComputeAlerts(si, nil, nil, now, true, WithRecentVolumes(seen)) {
		m[a.ID] = a
	}
	return m
}

func TestDiskThatVanishedIsWarnedForOneHourOnly(t *testing.T) {
	now := time.Date(2026, 12, 10, 20, 0, 0, 0, time.FixedZone("WIB", 7*3600))
	main := vol("utama", 10, func(v *system.Volume) { v.Mount = system.DataMount })
	seen := func(name string, ago time.Duration) SeenVolume {
		return SeenVolume{Mount: "/Volumes/" + name, Name: name, LastT: now.Add(-ago).Unix()}
	}
	m := goneAlerts(now, []system.Volume{main, vol("ada", 10)},
		seen("ada", time.Minute), seen("baru", 5*time.Minute), seen("pas", time.Hour), seen("lama", time.Hour+time.Second), seen("depan", -time.Minute))
	a, ok := m["vol-gone-/Volumes/baru"]
	if !ok || a.Level != "warn" || a.Code != "vol.gone" || a.Args["name"] != "baru" || a.Args["time"] != "19:55" || a.Link != "#/pantau" {
		t.Fatalf("disk yang baru hilang: %+v", a)
	}
	if _, ok := m["vol-gone-/Volumes/pas"]; !ok {
		t.Fatal("tepat 1 jam masih diperingatkan")
	}
	for _, id := range []string{"vol-gone-/Volumes/ada", "vol-gone-/Volumes/lama", "vol-gone-/Volumes/depan"} {
		if _, ok := m[id]; ok {
			t.Fatalf("tidak boleh diperingatkan: %s", id)
		}
	}
}

// Daftar disk gagal dibaca (tanpa disk utama): tidak boleh menuduh semua disk hilang.
func TestVanishedDiskIsNotClaimedWhenTheDiskListIsUnreadable(t *testing.T) {
	now := time.Unix(2_000_000_000, 0)
	s := SeenVolume{Mount: "/Volumes/usb", Name: "usb", LastT: now.Unix() - 60}
	for name, vs := range map[string][]system.Volume{"kosong": nil, "tanpa disk utama": {vol("lain", 10)}} {
		if _, ok := goneAlerts(now, vs, s)["vol-gone-/Volumes/usb"]; ok {
			t.Fatalf("%s: daftar tak terbaca, jangan memperingatkan", name)
		}
	}
	if _, ok := goneAlerts(now, []system.Volume{vol("utama", 10, func(v *system.Volume) { v.Mount = system.DataMount })}, s)["vol-gone-/Volumes/usb"]; !ok {
		t.Fatal("daftar terbaca dan disk tidak ada: harus diperingatkan")
	}
}
