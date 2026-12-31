package sites

import (
	"os"
	"path/filepath"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// siteLog is the format of the log that a site writes for itself: the usual one of nginx, without the passwords and keys that an address can hold. `macpanel waf`
// defines it in guard/logs.conf (cli/labcli/waf.py).
const siteLog = "macpanel_site"

// logFormat is what stands behind the name of that log. Nothing as long as the format is not defined: nginx refuses an unknown one.
func logFormat(a *core.App) string {
	if _, err := os.Stat(filepath.Join(a.NginxDir, "guard", "logs.conf")); err != nil {
		return ""
	}
	return " " + siteLog
}
