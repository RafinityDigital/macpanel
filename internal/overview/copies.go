package overview

import (
	"fmt"
	"maps"
	"slices"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/sites"
)

const oldCopiesID = "previews-old"

// copyAlerts: a test copy that could not be updated, and one alert for all copies that nobody uses. Whether a copy answers is not checked: what is tried out there
// may be broken.
func copyAlerts(a *core.App, u *unread) []Alert {
	all, known := a.Copies()
	if !known {
		u.prefix("preview")
		return nil
	}
	out := []Alert{}
	for _, name := range slices.Sorted(maps.Keys(all.By)) {
		c := all.By[name]
		x, host := Alert{ID: "preview-" + name, Level: "warn", Link: "#/website/" + c.Parent + "/cabang"}, name+"."+a.TLD
		switch c.State {
		case "failed":
			x.Title, x.Detail = "Salinan uji "+host+" gagal diperbarui", "Versi sebelumnya masih dipakai. Buka tab Cabang untuk melihat sebabnya."
			out = append(out, coded(x, "preview.failed", map[string]any{"host": host}))
		case "stuck":
			x.Title, x.Detail = "Salinan uji "+host+" berhenti di tengah jalan", "Buka tab Cabang, lalu perbarui lagi atau hapus."
			out = append(out, coded(x, "preview.stuck", map[string]any{"host": host}))
		}
	}
	old, ok := sites.OldCopies(a)
	if !ok {
		u.id(oldCopiesID)
	}
	if len(old) > 0 {
		link := "#/website/" + all.By[old[0]].Parent + "/cabang"
		if slices.ContainsFunc(old, func(n string) bool { return all.By[n].Parent != all.By[old[0]].Parent }) {
			link = "#/website"
		}
		names, days := atMost(old, 3), all.RemindDays()
		out = append(out, coded(Alert{ID: oldCopiesID, Level: "warn", Title: "Salinan uji lama tidak dipakai", Detail: fmt.Sprintf("%s: tidak dibuka dan tidak ada push selama %d hari.", names, days), Link: link},
			"preview.old", map[string]any{"names": names, "n": days}))
	}
	return out
}
