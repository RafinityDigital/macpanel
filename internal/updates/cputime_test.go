package updates

import (
	"syscall"
	"testing"
	"time"
)

// cheap fails when work used the processor for longer than limit. Not the clock: on a busy machine that also counts what the other tests take.
func cheap(t *testing.T, name string, limit time.Duration, work func()) {
	t.Helper()
	used := func() time.Duration {
		var u syscall.Rusage
		if err := syscall.Getrusage(syscall.RUSAGE_SELF, &u); err != nil {
			t.Fatal(err)
		}
		return time.Duration(u.Utime.Nano() + u.Stime.Nano())
	}
	before := used()
	work()
	if d := used() - before; d > limit {
		t.Errorf("%s took %s of processor time", name, d)
	}
}
