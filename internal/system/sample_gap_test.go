package system

import (
	"errors"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const vmOK = "Mach Virtual Memory Statistics: (page size of 16384 bytes)\nAnonymous pages:   100000.\nPages purgeable:   0.\nPages wired down:   50000.\nPages occupied by compressor:   0.\n"

// `top` running past its time limit (exactly when the Mac is busy) used to show up as "CPU 0%" in Overview.
func TestAFailedReadNeverShowsAsZeroLoad(t *testing.T) {
	st, err := store.OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Unix(1_800_000_000, 0)
	a := &core.App{Store: st, Home: t.TempDir(), Root: t.TempDir(), LabBin: "/usr/bin/false", Now: func() time.Time { return now }}
	top, vm := "CPU usage: 10.0% user, 10.0% sys, 80.0% idle\n", vmOK
	c := NewCollector(a)
	c.Disk = func() (uint64, uint64) { return 100, 40 }
	c.Runner = func(_ time.Duration, name string, args ...string) (string, error) {
		out := ""
		switch {
		case strings.HasSuffix(name, "/top"):
			out = top
		case strings.HasSuffix(name, "/vm_stat"):
			out = vm
		case strings.HasSuffix(name, "/sysctl") && args[len(args)-1] == "hw.memsize":
			return "17179869184\n", nil
		}
		if out == "" {
			return "", errors.New("timeout")
		}
		return out, nil
	}
	SetCollector(a, c)
	read := func() SystemInfo {
		now = now.Add(30 * time.Second)
		c.Sample(now)
		return CachedSystemInfo(a)
	}
	first := read()
	if first.CPU != 20 || first.Mem < 10 || first.SampleAt != now.Unix() {
		t.Fatalf("precondition: %+v", first)
	}
	good := now.Unix()
	top = ""
	if si := read(); si.CPU != 20 || si.Mem != first.Mem || si.SampleAt != good {
		t.Fatalf("CPU not readable: should be the last valid value with its time, not zero: cpu=%v mem=%v at=%v", si.CPU, si.Mem, si.SampleAt)
	}
	vm = ""
	if si := read(); si.CPU != 20 || si.Mem != first.Mem || si.SampleAt != good {
		t.Fatalf("both failed: %v %v %v", si.CPU, si.Mem, si.SampleAt)
	}
	for i := 0; i < 11; i++ {
		read()
	}
	if si := read(); si.SampleAt != 0 {
		t.Fatalf("after 5 minutes without a new value it should show as unknown: %v", si.SampleAt)
	}
	top, vm = "CPU usage: 1.0% user, 1.0% sys, 98.0% idle\n", vmOK
	if si := read(); si.CPU != 2 || si.SampleAt != now.Unix() {
		t.Fatalf("recovered: %v %v", si.CPU, si.SampleAt)
	}
}

func TestANeverReadValueIsUnknownNotZero(t *testing.T) {
	st, err := store.OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Unix(1_800_000_000, 0)
	a := &core.App{Store: st, Home: t.TempDir(), Root: t.TempDir(), LabBin: "/usr/bin/false", Now: func() time.Time { return now }}
	c := NewCollector(a)
	c.Disk = func() (uint64, uint64) { return 100, 40 }
	c.Runner = func(_ time.Duration, name string, args ...string) (string, error) {
		if strings.HasSuffix(name, "/top") {
			return "CPU usage: 10.0% user, 10.0% sys, 80.0% idle\n", nil
		}
		return "", errors.New("timeout")
	}
	SetCollector(a, c)
	c.Sample(now)
	if si := CachedSystemInfo(a); si.SampleAt != 0 {
		t.Fatalf("memory was never read, so there should be no complete sample yet: %+v", si.SampleAt)
	}
}
