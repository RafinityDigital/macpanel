package warp

import (
	"sync"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// netMu: one system proxy change at a time. dohMu: the same for encrypted DNS.
//
// Actions that turn something on or change it take a.Mu (one mutating action in the whole panel) THEN this lock, always in that order. Actions that turn it off
// take only this lock: getting the internet back must not wait for an update or a restore that runs for hours, but it still does not interrupt a start that is
// in progress. That is why long jobs that do not turn on the proxy (importing accounts, refreshing a subscription, installing a package) only take a.Mu.
func netMu(a *core.App) *sync.Mutex { return core.Local[sync.Mutex](a, "warp-net") }
func dohMu(a *core.App) *sync.Mutex { return core.Local[sync.Mutex](a, "warp-doh") }

// lockBoth locks both and returns the function that unlocks them.
func lockBoth(a *core.App, n *sync.Mutex) func() {
	a.Mu.Lock()
	n.Lock()
	return func() { n.Unlock(); a.Mu.Unlock() }
}

// mutate = core.App.Mutate for proxy changes.
func mutate(a *core.App, args []string) core.Result {
	defer lockBoth(a, netMu(a))()
	defer a.MutGen.Add(1)
	return a.RunLab(args, "")
}

// turnOff runs an action that puts things back, without queuing behind other jobs.
func turnOff(a *core.App, args []string) core.Result { return release(a, netMu(a), args) }

func release(a *core.App, n *sync.Mutex, args []string) core.Result {
	n.Lock()
	defer n.Unlock()
	defer a.MutGen.Add(1)
	return a.RunLab(args, "")
}
