package system

import "testing"

const vmReal = `Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                    13796.
Pages wired down:                             147475.
Pages purgeable:                                6251.
"Translation faults":                        7825630.
File-backed pages:                            395261.
Anonymous pages:                              396316.
Pages occupied by compressor:                  58214.
`

func TestMemDetailMatchesUsedPercent(t *testing.T) {
	d := &MemDetail{}
	parseMemDetail(vmReal, d)
	const pg = 16384
	if d.App == nil || *d.App != (396316-6251)*pg || *d.Wired != 147475*pg || *d.Compressed != 58214*pg || *d.Cached != (395261+6251)*pg {
		t.Fatalf("wrong breakdown: %+v", d)
	}
	total := uint64(16 << 30)
	pct, ok := parseVMStat(vmReal, total)
	sum := float64(*d.App+*d.Wired+*d.Compressed) / float64(total) * 100
	if !ok || pct != sum {
		t.Fatalf("app+wired+compressed (%.4f) should equal the used percentage (%.4f)", sum, pct)
	}
}

func TestMemDetailUnknownStaysNil(t *testing.T) {
	d := &MemDetail{}
	parseMemDetail("bukan vm_stat", d)
	parseSwap("{ 1.00 2.00 3.00 }", d)
	if d.App != nil || d.Wired != nil || d.SwapTotal != nil || d.SwapUsed != nil || parsePressure("x") != "" {
		t.Fatalf("an unreadable value should be nil, not 0: %+v", d)
	}
}

func TestSwapAndPressure(t *testing.T) {
	d := &MemDetail{}
	parseSwap("total = 2048.00M  used = 512.50M  free = 1535.50M  (encrypted)", d)
	if *d.SwapTotal != 2048<<20 || *d.SwapUsed != uint64(512.5*1024*1024) {
		t.Fatalf("wrong swap: %d %d", *d.SwapTotal, *d.SwapUsed)
	}
	z := &MemDetail{}
	parseSwap("total = 0.00M  used = 0.00M  free = 0.00M  (encrypted)", z)
	if z.SwapTotal == nil || *z.SwapTotal != 0 {
		t.Fatal("swap 0 should still read as 0 (not used yet), not nil")
	}
	bad := &MemDetail{}
	parseSwap("total = 10.00M  used = 20.00M", bad)
	if bad.SwapUsed != nil {
		t.Fatal("used > total should be rejected")
	}
	for in, want := range map[string]string{"1\n": "normal", "2": "warn", "4": "critical", "3": ""} {
		if got := parsePressure(in); got != want {
			t.Fatalf("%q -> %q, want %q", in, got, want)
		}
	}
}
