package traffic

import "github.com/RafinityDigital/macpanel/internal/core"

// GuardRound is what Run does every ten seconds.
func GuardRound(a *core.App) {
	_ = Collect(a)
	guard(a)
	lookHome(a)
}
