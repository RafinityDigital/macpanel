package main

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/version"
)

// The version history of a panel that is new to it begins with the lines that `panel serve` wrote to its log, so what is written here must be read there.
func TestTheHistoryReadsTheLineThatServeWrites(t *testing.T) {
	ol, ov, oc, ob := lang, version.Version, version.Commit, version.Built
	t.Cleanup(func() { lang, version.Version, version.Commit, version.Built = ol, ov, oc, ob })
	built := time.Now().Add(-48 * time.Hour).Truncate(time.Minute)
	for _, l := range []string{"id", "en"} {
		home := t.TempDir()
		st, err := store.OpenStore(filepath.Join(home, "p.db"))
		if err != nil {
			t.Fatal(err)
		}
		lang, version.Version, version.Commit, version.Built = l, "v1.6.3-2-gabc1234", "abc1234", built.Unix()
		log := filepath.Join(home, "Library/Logs/panel.log")
		if err := os.MkdirAll(filepath.Dir(log), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(log, []byte(versionText()+"\n"), 0o600); err != nil {
			t.Fatal(err)
		}
		version.Version = "v1.7.0"
		app := server.NewApp(st, nil, core.Config{})
		app.Home = home
		ctx, stop := context.WithCancel(context.Background())
		stop()
		updates.RunHistory(ctx, app)
		rows, err := st.PanelVersions()
		if err != nil || len(rows) != 2 || rows[0].Version != "v1.6.3-2-gabc1234" || rows[0].At != built.Unix() || rows[1].Version != "v1.7.0" {
			t.Errorf("%s: %v %+v", l, err, rows)
		}
	}
}
