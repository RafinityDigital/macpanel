package system

import (
	"testing"
	"time"
)

func TestVolCacheServesFreshThenRefetchesWhenStale(t *testing.T) {
	var c volCache
	calls := 0
	fetch := func() ([]Volume, bool) { calls++; return []Volume{{Name: "A", Total: 10}}, true }
	t0 := time.Unix(1_800_000_000, 0)
	c.get(t0, fetch)
	c.get(t0.Add(volumesTTL-time.Second), fetch)
	if calls != 1 {
		t.Fatalf("lab must not be called again within the TTL: %d", calls)
	}
	c.get(t0.Add(volumesTTL+time.Second), fetch)
	if calls != 2 {
		t.Fatalf("should fetch again after the TTL: %d", calls)
	}
}

func TestVolCacheKeepsLastGoodOnFailureAndRetriesSoon(t *testing.T) {
	var c volCache
	ok := true
	calls := 0
	fetch := func() ([]Volume, bool) {
		calls++
		if ok {
			return []Volume{{Name: "HDD - RA"}}, true
		}
		return nil, false
	}
	t0 := time.Unix(1_800_000_000, 0)
	c.get(t0, fetch)
	ok = false
	got := c.get(t0.Add(2*volumesTTL), fetch)
	if len(got) != 1 || got[0].Name != "HDD - RA" {
		t.Fatalf("a failed read must not make disks disappear from the screen: %v", got)
	}
	n := calls
	c.get(t0.Add(2*volumesTTL+3*time.Second), fetch)
	if calls != n {
		t.Fatal("after a failure lab must not be called on every request")
	}
	ok = true
	c.get(t0.Add(2*volumesTTL+11*time.Second), fetch)
	if calls != n+1 {
		t.Fatal("should try again about 10 seconds after a failure")
	}
}

func TestVolCacheResetRefetchesButKeepsOldOnFailure(t *testing.T) {
	var c volCache
	t0 := time.Unix(1_800_000_000, 0)
	c.get(t0, func() ([]Volume, bool) { return []Volume{{Name: "HDD - RA"}}, true })
	c.reset()
	calls := 0
	got := c.get(t0.Add(time.Second), func() ([]Volume, bool) { calls++; return nil, false })
	if calls != 1 {
		t.Fatal("after a reset (disk mounted/unmounted) it should read again even within the TTL")
	}
	if len(got) != 1 {
		t.Fatalf("reading again and failing must not empty the list: %v", got)
	}
}

func TestDriveIDShape(t *testing.T) {
	for _, ok := range []string{"disk4", "disk5s1", "disk12s3"} {
		if !ValidDriveID(ok) {
			t.Errorf("%q should be valid", ok)
		}
	}
	for _, bad := range []string{"", "disk", "/dev/disk5s1", "disk5s1s1", "disk5s1 ", "-disk5", "disk5s", "disk12345"} {
		if ValidDriveID(bad) {
			t.Errorf("%q must not be valid", bad)
		}
	}
}

func TestVolCacheFirstFailureReturnsNilAndDoesNotPoisonCache(t *testing.T) {
	var c volCache
	if got := c.get(time.Unix(1, 0), func() ([]Volume, bool) { return nil, false }); got != nil {
		t.Fatalf("the first failure should give nil: %v", got)
	}
	if got := c.get(time.Unix(2, 0), func() ([]Volume, bool) { return []Volume{{Name: "X"}}, true }); len(got) != 1 {
		t.Fatal("after the first failure, the next attempt should run right away")
	}
}
