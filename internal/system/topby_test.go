package system

import "testing"

func TestTopByCPUAndMemoryFromOnePSCall(t *testing.T) {
	out := "  PID  %CPU    RSS COMM\n 1  30.6 590176 python3\n 2  0.0 485248 mediaanalysisd\n 3  45.0 10240 WindowServer\n 4  0.0 1024 launchd\n"
	all := parsePS(out, 100000)
	cpu := topBy(all, 2, func(p ProcInfo) float64 { return p.CPU })
	mem := topBy(all, 2, func(p ProcInfo) float64 { return p.RSSMB })
	if cpu[0].Name != "WindowServer" || cpu[1].Name != "python3" {
		t.Fatalf("cpu: %+v", cpu)
	}
	if mem[0].Name != "python3" || mem[1].Name != "mediaanalysisd" || mem[0].RSSMB != 590176.0/1024 {
		t.Fatalf("mem: %+v", mem)
	}
	if len(topBy(all, 10, func(p ProcInfo) float64 { return p.CPU })) != 4 || all[0].Name != "python3" {
		t.Fatal("n larger than the number of processes; the original order must not change")
	}
}
