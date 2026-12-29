package store

import (
	"path/filepath"
	"testing"
)

func TestUptimeAddsUpAndKeepsOutages(t *testing.T) {
	s, err := OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer s.DB.Close()
	const h = 1_800_000_000 / 3600 * 3600
	k := SiteTime{Site: "toko", T: h}
	for range 2 { // the panel writes an hour in parts
		if err := s.SaveUptime(map[SiteTime]Checks{k: {OK: 4, Fail: 1, MS: 40}, {Site: "blog", T: h}: {OK: 5, MS: 5}}, nil); err != nil {
			t.Fatal(err)
		}
	}
	if got, err := s.Uptime("toko", h, h); err != nil || len(got) != 1 || got[0].Checks != (Checks{OK: 8, Fail: 2, MS: 80}) {
		t.Fatalf("%+v %v", got, err)
	}
	if got, err := s.UptimeSums(h, h); err != nil || len(got) != 2 || got["blog"].OK != 10 {
		t.Fatalf("%+v %v", got, err)
	}
	o := Outage{Site: "toko", Start: h, Last: h + 60, Code: 502}
	for _, last := range []int64{h + 60, h + 300} { // the same outage, written again while it lasts
		o.Last = last
		if err := s.SaveUptime(nil, []Outage{o, {Site: "blog", Start: h, Last: h + 60, Back: h + 7200}}); err != nil {
			t.Fatal(err)
		}
	}
	if list, n, err := s.Outages("toko", h+300, h+300, 5); err != nil || n != 1 || len(list) != 1 || list[0] != o {
		t.Fatalf("%+v %d %v", list, n, err)
	}
	if _, n, _ := s.Outages("toko", h+301, h+9000, 5); n != 0 {
		t.Error("an outage before the period is not part of it")
	}
	if got, err := s.OutageSums(h, h+300); err != nil || len(got) != 2 || got[0] != (OutageSum{Site: "blog", N: 1, Longest: 7200}) || got[1].Longest != 300 {
		t.Fatalf("the longest first: %+v %v", got, err)
	}
	if open, err := s.ResumeOutages(h+200, h+400); err != nil || len(open) != 1 || open[0].Site != "toko" {
		t.Fatalf("a short stop of the panel: %+v %v", open, err)
	}
	for _, c := range []struct{ since, now int64 }{{h + 301, h + 9000}, {h - 9000, h + 200}} { // off for long; the clock went back
		if err := s.SaveUptime(nil, []Outage{o}); err != nil {
			t.Fatal(err)
		}
		if open, err := s.ResumeOutages(c.since, c.now); err != nil || len(open) != 0 {
			t.Fatalf("%+v %v", open, err)
		}
		if list, _, _ := s.Outages("toko", h, h+9000, 5); list[0].Back != OutageLost || list[0].Last != h+300 {
			t.Errorf("it ends at its last check: %+v", list)
		}
	}
	s.PruneUptime(h + 1)
	if got, _ := s.UptimeSites(); len(got) != 2 {
		t.Errorf("outages that reach into the kept time stay: %v", got)
	}
	if s.UptimeSince("toko") != 0 {
		t.Error("the old hours stay")
	}
	s.ForgetUptime("blog")
	s.PruneUptime(h + 301)
	if got, _ := s.UptimeSites(); len(got) != 0 {
		t.Errorf("%v", got)
	}
}
