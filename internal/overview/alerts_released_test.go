package overview_test

import (
	"strconv"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestDiskImagesAndReleasedDisksAreNotVanishedDisks(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	at := o.Now().Unix() - 60
	o.App.Store.AddVols(at, []store.VolPoint{
		{Mount: "/Volumes/Img", Name: "Img", Kind: "image", Total: 10, Used: 1},
		{Mount: "/Volumes/Lepas", Name: "Lepas", Kind: "external", Total: 10, Used: 1},
		{Mount: "/Volumes/Putus", Name: "Putus", Kind: "external", Total: 10, Used: 1},
	})
	o.App.Store.SetSetting("vol_released", `{"/Volumes/Lepas":`+itoa(at+5)+`,"/Volumes/Putus":`+itoa(at-5)+`}`)
	if got := overview.RecentVolumes(o.App); len(got) != 1 || got[0].Name != "Putus" {
		t.Fatalf("only the disk that dropped off by itself: %+v", got)
	}
}

func itoa(n int64) string { return strconv.FormatInt(n, 10) }
