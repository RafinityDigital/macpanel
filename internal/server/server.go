package server

import (
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/accounts"
	"github.com/RafinityDigital/macpanel/internal/auth"
	"github.com/RafinityDigital/macpanel/internal/backup"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/diskclean"
	"github.com/RafinityDigital/macpanel/internal/docker"
	"github.com/RafinityDigital/macpanel/internal/docs"
	"github.com/RafinityDigital/macpanel/internal/domain"
	"github.com/RafinityDigital/macpanel/internal/exposure"
	"github.com/RafinityDigital/macpanel/internal/firewall"
	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/jobs"
	"github.com/RafinityDigital/macpanel/internal/menubar"
	"github.com/RafinityDigital/macpanel/internal/netmon"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/panelaccess"
	"github.com/RafinityDigital/macpanel/internal/phpruntime"
	"github.com/RafinityDigital/macpanel/internal/redis"
	"github.com/RafinityDigital/macpanel/internal/services"
	"github.com/RafinityDigital/macpanel/internal/settings"
	"github.com/RafinityDigital/macpanel/internal/setup"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/tasks"
	"github.com/RafinityDigital/macpanel/internal/traffic"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/warp"
	"github.com/RafinityDigital/macpanel/internal/web"
)

// hRoutes: the routes that can be called with a token (for agents). min_scope = the minimum scope; when min_actions is filled, that scope is only enough for
// the actions it names and the rest needs "full".
func hRoutes(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	type row struct {
		Method     string   `json:"method"`
		Path       string   `json:"path"`
		MinScope   string   `json:"min_scope"`
		MinActions []string `json:"min_actions,omitempty"`
	}
	out := []row{}
	for _, rt := range Routes() {
		scope, only := core.TokenScope(rt.Method, rt.Path)
		if rt.Level != core.Full || scope == "" {
			continue
		}
		out = append(out, row{rt.Method, rt.Path, scope, only})
	}
	core.WriteJSON(w, 200, map[string]any{"routes": out, "note": "Aksi yang butuh verifikasi ulang (hapus, config, pasang, deploy, ...) butuh token 'full'; penghapusan wajib menyertakan confirm=<nama>. Rute yang tidak ada di daftar ini tidak tersedia lewat token."})
}

// dummyHash is computed once per process: argon2id is expensive on purpose, and the tests create hundreds of Apps.
var dummyHash = sync.OnceValue(func() string { return crypto.HashPassword("dummy-untuk-menyamakan-waktu") })

func NewApp(st *store.Store, key []byte, cfg core.Config) *core.App {
	home, _ := os.UserHomeDir()
	root := os.Getenv("MACPANEL_HOME")
	if root == "" {
		root = filepath.Join(home, "MacPanel")
	}
	return &core.App{Store: st, Key: key, Cfg: cfg, Dummy: dummyHash(), Now: time.Now,
		LabBin: core.CLI(root), Home: home, Root: root, Wwwroot: filepath.Join(root, "wwwroot"), SitesDir: filepath.Join(root, "server/nginx/sites"), ApacheDir: filepath.Join(root, "server/apache/sites"), TLD: core.ReadTLD(root), ProbeAddr: core.EnvOr("MACPANEL_PROBE_ADDR", "127.0.0.1:443"), Timeout: 120 * time.Second, LongTimeout: 30 * time.Minute,
		NginxDir: filepath.Join(root, "server/nginx"), CertDir: "/opt/homebrew/etc/nginx/certs", LogDir: "/opt/homebrew/var/log/nginx/sites", ErrLog: "/opt/homebrew/var/log/nginx/error.log"}
}

// Routes is the ONLY list of routes. A test makes sure that everything that is not Public refuses a request without a session.
func Routes() []core.Route {
	return []core.Route{
		{Method: "GET", Path: "/healthz", Level: core.Public, H: system.Health},
		{Method: "POST", Path: "/api/auth/login", Level: core.Public, H: auth.Login},
		{Method: "POST", Path: "/api/auth/totp", Level: core.Pwd, H: auth.TOTP},
		{Method: "POST", Path: "/api/auth/logout", Level: core.Any, H: auth.Logout},
		{Method: "POST", Path: "/api/auth/stepup", Level: core.Full, H: auth.StepUp},
		{Method: "GET", Path: "/api/me", Level: core.Full, H: auth.Me},
		{Method: "GET", Path: "/api/settings/public", Level: core.Public, H: settings.PanelSettingsPublic},
		{Method: "GET", Path: "/api/settings", Level: core.Full, H: settings.PanelSettingsGet},
		{Method: "POST", Path: "/api/settings", Level: core.Full, H: settings.PanelSettingsSet},
		{Method: "GET", Path: "/api/routes", Level: core.Full, H: hRoutes},
		{Method: "GET", Path: "/api/me/2fa", Level: core.Full, H: auth.Get2FA},
		{Method: "POST", Path: "/api/me/2fa/setup", Level: core.Full, H: auth.Setup2FA},
		{Method: "POST", Path: "/api/me/2fa/enable", Level: core.Full, H: auth.Enable2FA},
		{Method: "POST", Path: "/api/me/2fa/disable", Level: core.Full, H: auth.Disable2FA},
		{Method: "GET", Path: "/api/me/tokens", Level: core.Full, H: auth.TokensList},
		{Method: "POST", Path: "/api/me/tokens", Level: core.Full, H: auth.TokenCreate},
		{Method: "POST", Path: "/api/me/tokens/revoke", Level: core.Full, H: auth.TokenRevoke},
		{Method: "GET", Path: "/api/audit", Level: core.Full, H: auth.Audit},
		{Method: "GET", Path: "/api/sites", Level: core.Full, H: sites.SitesRich},
		{Method: "POST", Path: "/api/sites", Level: core.Full, H: sites.SiteAdd},
		{Method: "POST", Path: "/api/sites/new", Level: core.Full, H: sites.SiteNew},
		{Method: "POST", Path: "/api/sites/git", Level: core.Full, H: sites.SiteGit},
		{Method: "GET", Path: "/api/sites/app", Level: core.Full, H: sites.AppCheckGet},
		{Method: "POST", Path: "/api/sites/app", Level: core.Full, H: sites.AppInstall},
		{Method: "GET", Path: "/api/sites/folders", Level: core.Full, H: sites.Folders},
		{Method: "POST", Path: "/api/sites/replaced", Level: core.Full, H: sites.Replaced},
		{Method: "GET", Path: "/api/sites/{name}/folder", Level: core.Full, H: sites.Folder},
		{Method: "GET", Path: "/api/sites/{name}/laravel", Level: core.Full, H: deploy.LaravelStatus},
		{Method: "POST", Path: "/api/sites/{name}/laravel", Level: core.Full, H: deploy.LaravelSetup},
		{Method: "POST", Path: "/api/sites/{name}/deploy/key", Level: core.Full, H: deploy.UseKey},
		{Method: "GET", Path: "/api/deploy/key", Level: core.Full, H: deploy.KeyGet},
		{Method: "POST", Path: "/api/deploy/key", Level: core.Full, H: deploy.KeyCreate},
		{Method: "POST", Path: "/api/deploy/host/check", Level: core.Full, H: deploy.HostCheck},
		{Method: "POST", Path: "/api/deploy/host/accept", Level: core.Full, H: deploy.HostAccept},
		{Method: "POST", Path: "/api/sites/{name}/remove", Level: core.Full, H: sites.SiteRemove},
		{Method: "GET", Path: "/api/db", Level: core.Full, H: databases.DBList},
		{Method: "GET", Path: "/api/db/sizes", Level: core.Full, H: databases.DBSizes},
		{Method: "POST", Path: "/api/db", Level: core.Full, H: databases.DBCreate},
		{Method: "GET", Path: "/api/db/{engine}/versions", Level: core.Full, H: databases.DBVersionList},
		{Method: "POST", Path: "/api/db/{engine}/upgrade", Level: core.Full, H: databases.DBUpgrade},
		{Method: "GET", Path: "/api/db/{engine}/slow", Level: core.Full, H: databases.SlowGet},
		{Method: "POST", Path: "/api/db/{engine}/slow", Level: core.Full, H: databases.SlowSet},
		{Method: "POST", Path: "/api/db/{engine}/install", Level: core.Full, H: databases.DBInstall},
		{Method: "GET", Path: "/api/setup/check", Level: core.Full, H: setup.Check},
		{Method: "POST", Path: "/api/setup/card", Level: core.Full, H: setup.Card},
		{Method: "GET", Path: "/api/setup/plan/{part}", Level: core.Full, H: setup.Plan},
		{Method: "POST", Path: "/api/setup/{part}/install", Level: core.Full, H: setup.Install},
		{Method: "POST", Path: "/api/db/{engine}/{name}/dump", Level: core.Full, H: databases.DBDump},
		{Method: "POST", Path: "/api/db/{engine}/{name}/drop", Level: core.Full, H: databases.DBDrop},
		{Method: "GET", Path: "/api/jobs", Level: core.Full, H: jobs.Jobs},
		{Method: "GET", Path: "/api/sites/{name}/settings", Level: core.Full, H: sites.SettingsGet},
		{Method: "POST", Path: "/api/sites/{name}/settings", Level: core.Full, H: sites.SettingsSet},
		{Method: "GET", Path: "/api/sites/{name}/config", Level: core.Full, H: sites.ConfigGet},
		{Method: "POST", Path: "/api/sites/{name}/config", Level: core.Full, H: sites.ConfigSet},
		{Method: "POST", Path: "/api/sites/{name}/restore", Level: core.Full, H: sites.Restore},
		{Method: "GET", Path: "/api/sites/{name}/public", Level: core.Full, H: sites.PublicGet},
		{Method: "POST", Path: "/api/sites/{name}/public/on", Level: core.Full, H: sites.PublicOn},
		{Method: "POST", Path: "/api/sites/{name}/public/time", Level: core.Full, H: sites.PublicTime},
		{Method: "POST", Path: "/api/sites/{name}/public/off", Level: core.Full, H: sites.PublicOff},
		{Method: "POST", Path: "/api/sites/{name}/public/fixed", Level: core.Full, H: sites.PublicFixed},
		{Method: "POST", Path: "/api/sites/{name}/public/https", Level: core.Full, H: sites.PublicHTTPS},
		{Method: "POST", Path: "/api/sites/{name}/public/auth", Level: core.Full, H: sites.PublicAuth},
		{Method: "GET", Path: "/api/sites/{name}/public/check", Level: core.Full, H: sites.PublicCheck},
		{Method: "GET", Path: "/api/sites/{name}/isolate", Level: core.Full, H: sites.IsolateGet},
		{Method: "POST", Path: "/api/sites/{name}/isolate/on", Level: core.Full, H: sites.IsolateOn},
		{Method: "POST", Path: "/api/sites/{name}/isolate/off", Level: core.Full, H: sites.IsolateOff},
		{Method: "POST", Path: "/api/sites/{name}/isolate/allow", Level: core.Full, H: sites.IsolateAllow},
		{Method: "POST", Path: "/api/sites/{name}/isolate/revoke", Level: core.Full, H: sites.IsolateRevoke},
		{Method: "GET", Path: "/api/public/emergency", Level: core.Full, H: traffic.EmergencyGet},
		{Method: "POST", Path: "/api/public/emergency", Level: core.Full, H: traffic.EmergencySet},
		{Method: "GET", Path: "/api/public/domain", Level: core.Full, H: sites.DomainGet},
		{Method: "POST", Path: "/api/public/domain", Level: core.Full, H: sites.DomainSet},
		{Method: "POST", Path: "/api/public/domain/login", Level: core.Full, H: sites.DomainLogin},
		{Method: "POST", Path: "/api/public/domain/remove", Level: core.Full, H: sites.DomainRemove},
		{Method: "POST", Path: "/api/public/hook", Level: core.Full, H: sites.PublicHook},
		{Method: "GET", Path: "/api/sites/{name}/pages", Level: core.Full, H: sites.PagesGet},
		{Method: "POST", Path: "/api/sites/{name}/pages", Level: core.Full, H: sites.PagesSet},
		{Method: "POST", Path: "/api/sites/{name}/maintenance", Level: core.Full, H: sites.PagesMaintenance},
		{Method: "GET", Path: "/api/sites/{name}/ssl", Level: core.Full, H: sites.SSLGet},
		{Method: "POST", Path: "/api/sites/{name}/ssl/renew", Level: core.Full, H: sites.SSLRenew},
		{Method: "GET", Path: "/api/sites/{name}/logs", Level: core.Full, H: sites.Logs},
		{Method: "GET", Path: "/api/jobs/active", Level: core.Full, H: jobs.Active},
		{Method: "GET", Path: "/api/jobs/{id}", Level: core.Full, H: jobs.Job},
		{Method: "POST", Path: "/api/jobs/{id}/delete", Level: core.Full, H: jobs.Delete},
		{Method: "POST", Path: "/api/jobs/delete", Level: core.Full, H: jobs.DeleteMany},
		{Method: "GET", Path: "/api/db/{engine}/{name}/dumps", Level: core.Full, H: databases.DBDumps},
		{Method: "POST", Path: "/api/db/{engine}/{name}/restore", Level: core.Full, H: databases.DBRestore},
		{Method: "GET", Path: "/api/php/{version}/ext", Level: core.Full, H: phpruntime.ExtListHandler},
		{Method: "POST", Path: "/api/php/{version}/ext/{name}/{action}", Level: core.Full, H: phpruntime.ExtAction},
		{Method: "GET", Path: "/api/php/{version}/ini", Level: core.Full, H: phpruntime.IniGet},
		{Method: "POST", Path: "/api/php/{version}/ini", Level: core.Full, H: phpruntime.IniSet},
		{Method: "GET", Path: "/api/composer", Level: core.Full, H: phpruntime.Composer},
		{Method: "POST", Path: "/api/composer/{action}", Level: core.Full, H: phpruntime.ComposerAct},
		{Method: "GET", Path: "/api/sites/{name}/deploy", Level: core.Full, H: deploy.DeployInfoHandler},
		{Method: "POST", Path: "/api/sites/{name}/deploy", Level: core.Full, H: deploy.DeployRun},
		{Method: "GET", Path: "/api/sites/{name}/deploy/history", Level: core.Full, H: deploy.History},
		{Method: "POST", Path: "/api/sites/{name}/deploy/rollback", Level: core.Full, H: deploy.Rollback},
		{Method: "GET", Path: "/api/backups", Level: core.Full, H: backup.Backups},
		{Method: "GET", Path: "/api/alerts", Level: core.Full, H: overview.Alerts},
		{Method: "POST", Path: "/api/alerts/read", Level: core.Full, H: overview.AlertsRead},
		{Method: "GET", Path: "/api/alerts/history", Level: core.Full, H: overview.AlertsHistory},
		{Method: "POST", Path: "/api/alerts/history/clear", Level: core.Full, H: overview.AlertsHistoryClear},
		{Method: "GET", Path: "/api/sites/{name}/queue", Level: core.Full, H: deploy.Queue},
		{Method: "POST", Path: "/api/sites/{name}/queue", Level: core.Full, H: deploy.QueueAct},
		{Method: "GET", Path: "/api/sites/{name}/hook", Level: core.Full, H: deploy.HookGet},
		{Method: "POST", Path: "/api/sites/{name}/hook", Level: core.Full, H: deploy.HookSet},
		{Method: "POST", Path: "/api/sites/{name}/hook/remove", Level: core.Full, H: deploy.HookDel},
		{Method: "GET", Path: "/api/backups/prune-preview", Level: core.Full, H: backup.BackupPrunePreview},
		{Method: "POST", Path: "/api/backups/prune", Level: core.Full, H: backup.BackupPrune},
		{Method: "POST", Path: "/api/backups/delete", Level: core.Full, H: backup.BackupDelete},
		{Method: "GET", Path: "/api/backups/extras", Level: core.Full, H: backup.BackupExtras},
		{Method: "GET", Path: "/api/backups/extras-preview", Level: core.Full, H: backup.BackupExtrasPreview},
		{Method: "POST", Path: "/api/backups/extras", Level: core.Full, H: backup.BackupExtrasClean},
		{Method: "POST", Path: "/api/installer", Level: core.Full, H: sites.Install},
		{Method: "POST", Path: "/api/sites/{name}/clone", Level: core.Full, H: sites.Clone},
		{Method: "GET", Path: "/api/sites/{name}/previews", Level: core.Full, H: sites.Previews},
		{Method: "POST", Path: "/api/sites/{name}/previews", Level: core.Full, H: sites.PreviewCreate},
		{Method: "GET", Path: "/api/sites/{name}/previews/check", Level: core.Full, H: sites.PreviewsCheck},
		{Method: "GET", Path: "/api/sites/{name}/previews/branches", Level: core.Full, H: sites.PreviewsBranches},
		{Method: "POST", Path: "/api/sites/{name}/previews/settings", Level: core.Full, H: sites.PreviewsSettings},
		{Method: "POST", Path: "/api/sites/{name}/preview/update", Level: core.Full, H: sites.PreviewUpdate},
		{Method: "POST", Path: "/api/sites/{name}/preview/refill", Level: core.Full, H: sites.PreviewRefill},
		{Method: "POST", Path: "/api/sites/{name}/preview/keep", Level: core.Full, H: sites.PreviewKeep},
		{Method: "POST", Path: "/api/sites/{name}/preview/net", Level: core.Full, H: sites.PreviewNet},
		{Method: "POST", Path: "/api/sites/{name}/preview/remove", Level: core.Full, H: sites.PreviewRemove},
		{Method: "GET", Path: "/api/redis/info", Level: core.Full, H: redis.RedisInfo},
		{Method: "GET", Path: "/api/redis/scan", Level: core.Full, H: redis.RedisScan},
		{Method: "POST", Path: "/api/redis/get", Level: core.Full, H: redis.RedisGet},
		{Method: "POST", Path: "/api/redis/del", Level: core.Full, H: redis.RedisDel},
		{Method: "POST", Path: "/api/me/lang", Level: core.Full, H: auth.MyLang},
		{Method: "POST", Path: "/api/me/profile", Level: core.Full, H: auth.MyProfile},
		{Method: "POST", Path: "/api/me/password", Level: core.Full, H: auth.MyPassword},
		{Method: "GET", Path: "/api/me/devices", Level: core.Full, H: auth.Devices},
		{Method: "GET", Path: "/api/docs", Level: core.Full, H: docs.Docs},
		{Method: "POST", Path: "/api/me/devices/revoke", Level: core.Full, H: auth.DeviceRevoke},
		{Method: "GET", Path: "/api/me/sessions", Level: core.Full, H: auth.Sessions},
		{Method: "POST", Path: "/api/me/sessions/revoke", Level: core.Full, H: auth.SessionRevoke},
		{Method: "POST", Path: "/api/me/sessions/revoke-others", Level: core.Full, H: auth.SessionRevokeOthers},
		{Method: "POST", Path: "/api/security/session-idle", Level: core.Full, H: auth.SessionIdle},
		{Method: "GET", Path: "/api/security/logins", Level: core.Full, H: auth.LoginHistory},
		{Method: "GET", Path: "/api/security/new-logins", Level: core.Full, H: auth.NewLogins},
		{Method: "POST", Path: "/api/security/new-logins/ack", Level: core.Full, H: auth.NewLoginAck},
		{Method: "GET", Path: "/api/security/panel-access", Level: core.Full, H: panelaccess.Status},
		{Method: "POST", Path: "/api/security/panel-access", Level: core.Full, H: panelaccess.Apply},
		{Method: "GET", Path: "/api/sys/procs", Level: core.Full, H: system.SysProcs},
		{Method: "POST", Path: "/api/sys/kill", Level: core.Full, H: system.SysKill},
		{Method: "GET", Path: "/api/sys/disk", Level: core.Full, H: system.SysDisk},
		{Method: "POST", Path: "/api/sys/disk/recount", Level: core.Full, H: system.SysDiskRecount},
		{Method: "GET", Path: "/api/sys/folder", Level: core.Full, H: system.SysFolder},
		{Method: "GET", Path: "/api/sys/vol", Level: core.Full, H: system.SysVol},
		{Method: "POST", Path: "/api/sys/vol/scan", Level: core.Full, H: system.SysVolScan},
		{Method: "GET", Path: "/api/sys/volumes", Level: core.Full, H: system.SysVolumes},
		{Method: "GET", Path: "/api/sys/drives", Level: core.Full, H: system.SysDrives},
		{Method: "GET", Path: "/api/sys/drive/check", Level: core.Full, H: system.SysDriveCheck},
		{Method: "POST", Path: "/api/sys/drive", Level: core.Full, H: system.SysDriveAct},
		{Method: "GET", Path: "/api/sys/security", Level: core.Full, H: system.SysSecurity},
		{Method: "GET", Path: "/api/docker", Level: core.Full, H: docker.DockerOverview},
		{Method: "GET", Path: "/api/docker/stats", Level: core.Full, H: docker.DockerStats},
		{Method: "GET", Path: "/api/docker/dependents", Level: core.Full, H: docker.DockerDependents},
		{Method: "GET", Path: "/api/docker/containers/{id}/logs", Level: core.Full, H: docker.DockerLogs},
		{Method: "POST", Path: "/api/docker/containers/{id}/{action}", Level: core.Full, H: docker.DockerContainer},
		{Method: "POST", Path: "/api/docker/images/pull", Level: core.Full, H: docker.DockerPull},
		{Method: "POST", Path: "/api/docker/images/remove", Level: core.Full, H: docker.DockerImageRemove},
		{Method: "POST", Path: "/api/docker/images/prune", Level: core.Full, H: docker.DockerPrune},
		{Method: "POST", Path: "/api/docker/power", Level: core.Full, H: docker.DockerPower},
		{Method: "GET", Path: "/api/docker/location", Level: core.Full, H: docker.DockerLocation},
		{Method: "POST", Path: "/api/docker/location/move", Level: core.Full, H: docker.DockerLocationMove},
		{Method: "POST", Path: "/api/docker/location/forget-backup", Level: core.Full, H: docker.DockerLocationForget},
		{Method: "GET", Path: "/api/docker/apps", Level: core.Full, H: docker.DockerApps},
		{Method: "GET", Path: "/api/docker/apps/{id}/versions", Level: core.Full, H: docker.DockerAppVersions},
		{Method: "POST", Path: "/api/docker/apps/{id}/install", Level: core.Full, H: docker.DockerAppInstall},
		{Method: "POST", Path: "/api/docker/apps/{id}/remove", Level: core.Full, H: docker.DockerAppRemove},
		{Method: "GET", Path: "/api/docker/apps/{id}/inspect", Level: core.Full, H: docker.DockerAppInspect},
		{Method: "GET", Path: "/api/docker/catalog/sources", Level: core.Full, H: docker.CatalogSources},
		{Method: "POST", Path: "/api/docker/catalog/sources", Level: core.Full, H: docker.CatalogSourceAdd},
		{Method: "POST", Path: "/api/docker/catalog/sources/{id}/{action}", Level: core.Full, H: docker.CatalogSourceAction},
		{Method: "GET", Path: "/api/docker/compose/{project}/logs", Level: core.Full, H: docker.DockerComposeLogs},
		{Method: "POST", Path: "/api/docker/compose/{project}/{action}", Level: core.Full, H: docker.DockerComposeAction},
		{Method: "GET", Path: "/api/sys/dns", Level: core.Full, H: system.SysDNS},
		{Method: "GET", Path: "/api/sites/{name}/stats", Level: core.Full, H: sites.SiteStats},
		{Method: "GET", Path: "/api/sites/{name}/uptime", Level: core.Full, H: sites.Uptime},
		{Method: "GET", Path: "/api/uptime", Level: core.Full, H: sites.Uptimes},
		{Method: "GET", Path: "/api/sites/{name}/traffic", Level: core.Full, H: traffic.Site},
		{Method: "POST", Path: "/api/sites/{name}/waf", Level: core.Full, H: traffic.WAFSite},
		{Method: "POST", Path: "/api/sites/{name}/waf/test", Level: core.Full, H: traffic.WAFTest},
		{Method: "GET", Path: "/api/sites/{name}/waf/body", Level: core.Full, H: traffic.WAFBodySite},
		{Method: "POST", Path: "/api/sites/{name}/waf/body", Level: core.Full, H: traffic.WAFBodySet},
		{Method: "POST", Path: "/api/sites/{name}/waf/body/allow", Level: core.Full, H: traffic.WAFBodyAllow},
		{Method: "POST", Path: "/api/sites/{name}/waf/body/revoke", Level: core.Full, H: traffic.WAFBodyRevoke},
		{Method: "GET", Path: "/api/waf/body", Level: core.Full, H: traffic.WAFBody},
		{Method: "GET", Path: "/api/waf", Level: core.Full, H: traffic.WAF},
		{Method: "GET", Path: "/api/waf/events", Level: core.Full, H: traffic.WAFEvents},
		{Method: "POST", Path: "/api/waf/auto", Level: core.Full, H: traffic.WAFAuto},
		{Method: "POST", Path: "/api/waf/auto/look", Level: core.Full, H: traffic.WAFAutoLook},
		{Method: "POST", Path: "/api/waf/auto/release", Level: core.Full, H: traffic.WAFRelease},
		{Method: "GET", Path: "/api/waf/request", Level: core.Full, H: traffic.FindRequest},
		{Method: "POST", Path: "/api/waf/install", Level: core.Full, H: traffic.WAFInstall},
		{Method: "POST", Path: "/api/waf/ip", Level: core.Full, H: traffic.WAFIP},
		{Method: "POST", Path: "/api/waf/rule", Level: core.Full, H: traffic.WAFRule},
		{Method: "GET", Path: "/api/traffic", Level: core.Full, H: traffic.All},
		{Method: "GET", Path: "/api/traffic/storage", Level: core.Full, H: traffic.Storage},
		{Method: "POST", Path: "/api/traffic/storage", Level: core.Full, H: traffic.SetStorage},
		{Method: "POST", Path: "/api/traffic/clear", Level: core.Full, H: traffic.Clear},
		{Method: "GET", Path: "/api/db/{engine}/{name}/users", Level: core.Full, H: databases.DBUsers},
		{Method: "POST", Path: "/api/db/{engine}/{name}/passwd", Level: core.Full, H: databases.DBPasswd},
		{Method: "POST", Path: "/api/db/{engine}/{name}/creds", Level: core.Full, H: databases.DBCreds},
		{Method: "GET", Path: "/api/backups/config", Level: core.Full, H: backup.BackupCfgGet},
		{Method: "POST", Path: "/api/backups/config", Level: core.Full, H: backup.BackupCfgSet},
		{Method: "GET", Path: "/api/backups/ls", Level: core.Full, H: backup.BackupLs},
		{Method: "POST", Path: "/api/backups/extract", Level: core.Full, H: backup.BackupExtract},
		{Method: "GET", Path: "/api/sites/{name}/auth", Level: core.Full, H: sites.AuthGet},
		{Method: "POST", Path: "/api/sites/{name}/auth/users", Level: core.Full, H: sites.AuthSet},
		{Method: "POST", Path: "/api/sites/{name}/auth/users/{user}/remove", Level: core.Full, H: sites.AuthDel},
		{Method: "GET", Path: "/api/sites/{name}/env", Level: core.Full, H: sites.EnvGet},
		{Method: "GET", Path: "/api/sites/{name}/env/keys", Level: core.Full, H: sites.EnvCompare},
		{Method: "POST", Path: "/api/sites/{name}/env", Level: core.Full, H: sites.EnvSet},
		{Method: "GET", Path: "/api/dbcfg/{engine}", Level: core.Full, H: databases.DBCfgGet},
		{Method: "POST", Path: "/api/dbcfg/{engine}", Level: core.Full, H: databases.DBCfgSet},
		{Method: "GET", Path: "/api/accounts", Level: core.Full, H: accounts.Accounts},
		{Method: "POST", Path: "/api/accounts", Level: core.Full, H: accounts.AccountCreate},
		{Method: "POST", Path: "/api/accounts/{name}/role", Level: core.Full, H: accounts.AccountRole},
		{Method: "POST", Path: "/api/accounts/{name}/disable", Level: core.Full, H: accounts.AccountDisable},
		{Method: "POST", Path: "/api/accounts/{name}/enable", Level: core.Full, H: accounts.AccountEnable},
		{Method: "POST", Path: "/api/accounts/{name}/reset", Level: core.Full, H: accounts.AccountReset},
		{Method: "POST", Path: "/api/accounts/{name}/2fa-off", Level: core.Full, H: accounts.Account2FAOff},
		{Method: "POST", Path: "/api/accounts/{name}/remove", Level: core.Full, H: accounts.AccountRemove},
		{Method: "GET", Path: "/api/db/{engine}/{name}/dbusers", Level: core.Full, H: databases.DBUserList},
		{Method: "POST", Path: "/api/db/{engine}/{name}/dbusers", Level: core.Full, H: databases.DBUserAdd},
		{Method: "POST", Path: "/api/db/{engine}/{name}/dbusers/{user}/passwd", Level: core.Full, H: databases.DBUserPasswd},
		{Method: "POST", Path: "/api/db/{engine}/{name}/dbusers/{user}/privs", Level: core.Full, H: databases.DBUserPrivs},
		{Method: "POST", Path: "/api/db/{engine}/{name}/dbusers/{user}/remove", Level: core.Full, H: databases.DBUserRemove},
		{Method: "POST", Path: "/api/dbroot/{engine}/passwd", Level: core.Full, H: databases.DBRootPasswd},
		{Method: "POST", Path: "/api/dbroot/{engine}/login", Level: core.Full, H: databases.DBRootLogin},
		{Method: "POST", Path: "/api/db/{engine}/{name}/upload", Level: core.Full, H: databases.DBUpload},
		{Method: "POST", Path: "/api/backups/run", Level: core.Full, H: backup.BackupRun},
		{Method: "GET", Path: "/api/backups/locations", Level: core.Full, H: backup.BackupLocations},
		{Method: "POST", Path: "/api/backups/location", Level: core.Full, H: backup.BackupLocationSet},
		{Method: "POST", Path: "/api/backups/move", Level: core.Full, H: backup.BackupMove},
		{Method: "POST", Path: "/api/backups/location/forget", Level: core.Full, H: backup.BackupLocationForget},
		{Method: "GET", Path: "/api/backups/folders", Level: core.Full, H: backup.Folders},
		{Method: "GET", Path: "/api/backups/folders/browse", Level: core.Full, H: backup.FoldersBrowse},
		{Method: "POST", Path: "/api/backups/folders", Level: core.Full, H: backup.FoldersSet},
		{Method: "GET", Path: "/api/restore/drill", Level: core.Full, H: backup.Drill},
		{Method: "POST", Path: "/api/restore/drill", Level: core.Full, H: backup.DrillRun},
		{Method: "POST", Path: "/api/restore/drill/every", Level: core.Full, H: backup.DrillEvery},
		{Method: "GET", Path: "/api/repos", Level: core.Full, H: deploy.Repos},
		{Method: "POST", Path: "/api/repos/mute", Level: core.Full, H: deploy.RepoMute},
		{Method: "GET", Path: "/api/pkgs/audit", Level: core.Full, H: updates.Audit},
		{Method: "POST", Path: "/api/pkgs/audit/mute", Level: core.Full, H: updates.AuditMute},
		{Method: "POST", Path: "/api/pkgs/audit/auto", Level: core.Full, H: updates.AuditAuto},
		{Method: "GET", Path: "/api/support", Level: core.Full, H: updates.Support},
		{Method: "GET", Path: "/api/backups/secrets", Level: core.Full, H: backup.SecretsGet},
		{Method: "POST", Path: "/api/backups/secrets", Level: core.Full, H: backup.SecretsSet},
		{Method: "POST", Path: "/api/backups/secrets/install", Level: core.Full, H: backup.SecretsTool},
		{Method: "GET", Path: "/api/restore/backups", Level: core.Full, H: backup.RestoreList},
		{Method: "GET", Path: "/api/restore/plan", Level: core.Full, H: backup.RestoreShow},
		{Method: "POST", Path: "/api/restore/check", Level: core.Full, H: backup.RestoreCheck},
		{Method: "POST", Path: "/api/restore/run", Level: core.Full, H: backup.RestoreRun},
		{Method: "POST", Path: "/api/restore/kept", Level: core.Full, H: backup.RestoreKept},
		{Method: "GET", Path: "/api/firewall", Level: core.Full, H: firewall.Status},
		{Method: "POST", Path: "/api/firewall/rules", Level: core.Full, H: firewall.SetRule},
		{Method: "POST", Path: "/api/firewall/confirm", Level: core.Full, H: firewall.Confirm},
		{Method: "POST", Path: "/api/firewall/install", Level: core.Full, H: firewall.Install},
		{Method: "POST", Path: "/api/firewall/uninstall", Level: core.Full, H: firewall.Uninstall},
		{Method: "GET", Path: "/api/warp", Level: core.Full, H: warp.Status},
		{Method: "POST", Path: "/api/warp/connect", Level: core.Full, H: warp.Connect},
		{Method: "POST", Path: "/api/warp/disconnect", Level: core.Full, H: warp.Disconnect},
		{Method: "POST", Path: "/api/warp/mode", Level: core.Full, H: warp.SetMode},
		{Method: "POST", Path: "/api/warp/sysproxy", Level: core.Full, H: warp.SetSysProxy},
		{Method: "POST", Path: "/api/warp/strict", Level: core.Full, H: warp.SetStrict},
		{Method: "GET", Path: "/api/tun", Level: core.Full, H: warp.TunStatus},
		{Method: "POST", Path: "/api/tun/setup", Level: core.Full, H: warp.TunSetup},
		{Method: "POST", Path: "/api/tun/remove", Level: core.Full, H: warp.TunRemove},
		{Method: "POST", Path: "/api/tun/{action}", Level: core.Full, H: warp.TunAction},
		{Method: "GET", Path: "/api/webrtc", Level: core.Full, H: warp.WebrtcStatus},
		{Method: "POST", Path: "/api/webrtc/firefox", Level: core.Full, H: warp.SetWebrtc},
		{Method: "POST", Path: "/api/warp/ip", Level: core.Full, H: warp.IPCheck},
		{Method: "GET", Path: "/api/domain", Level: core.Full, H: domain.Status},
		{Method: "POST", Path: "/api/domain/check", Level: core.Full, H: domain.Check},
		{Method: "POST", Path: "/api/domain/set", Level: core.Full, H: domain.Set},
		{Method: "POST", Path: "/api/domain/finish", Level: core.Full, H: domain.Finish},
		{Method: "POST", Path: "/api/domain/rollback", Level: core.Full, H: domain.Rollback},
		{Method: "GET", Path: "/api/dns/lock", Level: core.Full, H: domain.LockStatus},
		{Method: "POST", Path: "/api/dns/lock", Level: core.Full, H: domain.Lock},
		{Method: "POST", Path: "/api/dns/unlock", Level: core.Full, H: domain.Unlock},
		{Method: "GET", Path: "/api/doh", Level: core.Full, H: warp.DohStatus},
		{Method: "POST", Path: "/api/doh/test", Level: core.Full, H: warp.DohTest},
		{Method: "POST", Path: "/api/doh/on", Level: core.Full, H: warp.DohOn},
		{Method: "POST", Path: "/api/doh/off", Level: core.Full, H: warp.DohOff},
		{Method: "GET", Path: "/api/egress", Level: core.Full, H: warp.EgressStatus},
		{Method: "POST", Path: "/api/egress/sources", Level: core.Full, H: warp.EgressAdd},
		{Method: "POST", Path: "/api/egress/install-tool", Level: core.Full, H: warp.EgressInstallTool},
		{Method: "GET", Path: "/api/egress/{id}/servers", Level: core.Full, H: warp.EgressServers},
		{Method: "POST", Path: "/api/egress/{id}/servers", Level: core.Full, H: warp.EgressServerEdit},
		{Method: "POST", Path: "/api/egress/{id}/edit", Level: core.Full, H: warp.EgressEdit},
		{Method: "POST", Path: "/api/egress/{id}/pick", Level: core.Full, H: warp.EgressPick},
		{Method: "POST", Path: "/api/egress/{id}/{action}", Level: core.Full, H: warp.EgressAction},
		{Method: "GET", Path: "/api/warp/apps", Level: core.Full, H: warp.Apps},
		{Method: "POST", Path: "/api/warp/apps", Level: core.Full, H: warp.SetApp},
		{Method: "POST", Path: "/api/warp/install", Level: core.Full, H: warp.Install},
		{Method: "POST", Path: "/api/warp/uninstall", Level: core.Full, H: warp.Uninstall},
		{Method: "GET", Path: "/api/services", Level: core.Full, H: services.ServicesList},
		{Method: "POST", Path: "/api/services/{id}/autostart", Level: core.Full, H: services.ServiceAutostart},
		{Method: "POST", Path: "/api/services/{id}/{action}", Level: core.Full, H: services.ServiceAction},
		{Method: "GET", Path: "/api/services/{id}/logs", Level: core.Full, H: services.ServiceLogs},
		{Method: "GET", Path: "/api/menubar", Level: core.Full, H: menubar.Get},
		{Method: "POST", Path: "/api/menubar/offer", Level: core.Full, H: menubar.CloseOffer},
		{Method: "POST", Path: "/api/apps/{id}/install", Level: core.Full, H: services.AppInstall},
		{Method: "POST", Path: "/api/apps/{id}/remove", Level: core.Full, H: services.AppRemove},
		{Method: "POST", Path: "/api/sites/{name}/{action}", Level: core.Full, H: sites.SiteToggle},
		{Method: "GET", Path: "/api/metrics", Level: core.Full, H: system.Metrics},
		{Method: "GET", Path: "/api/history/storage", Level: core.Full, H: system.Storage},
		{Method: "POST", Path: "/api/history/retention", Level: core.Full, H: system.SetRetention},
		{Method: "POST", Path: "/api/audit/prune", Level: core.Full, H: system.PruneAuditBefore},
		{Method: "GET", Path: "/api/hw", Level: core.Full, H: hardware.Hardware},
		{Method: "GET", Path: "/api/hw/thresholds", Level: core.Full, H: hardware.ThresholdsGet},
		{Method: "GET", Path: "/api/exposure", Level: core.Full, H: exposure.Handler},
		{Method: "GET", Path: "/api/tailscale", Level: core.Full, H: system.TailscaleStatus},
		{Method: "GET", Path: "/api/clean", Level: core.Full, H: diskclean.Last},
		{Method: "POST", Path: "/api/clean/scan", Level: core.Full, H: diskclean.Scan},
		{Method: "POST", Path: "/api/clean/preview", Level: core.Full, H: diskclean.Preview},
		{Method: "POST", Path: "/api/clean/run", Level: core.Full, H: diskclean.Run},
		{Method: "GET", Path: "/api/clean/apps", Level: core.Full, H: diskclean.Apps},
		{Method: "POST", Path: "/api/clean/apps/scan", Level: core.Full, H: diskclean.AppsScan},
		{Method: "POST", Path: "/api/clean/apps/remove", Level: core.Full, H: diskclean.AppsRemove},
		{Method: "GET", Path: "/api/clean/optimize", Level: core.Full, H: diskclean.Optimize},
		{Method: "POST", Path: "/api/clean/agents/act", Level: core.Full, H: diskclean.AgentsAct},
		{Method: "POST", Path: "/api/clean/optimize/run", Level: core.Full, H: diskclean.OptimizeRun},
		{Method: "GET", Path: "/api/clean/purge", Level: core.Full, H: diskclean.Purge},
		{Method: "POST", Path: "/api/clean/purge/scan", Level: core.Full, H: diskclean.PurgeScan},
		{Method: "POST", Path: "/api/clean/purge/run", Level: core.Full, H: diskclean.PurgeRun},
		{Method: "GET", Path: "/api/clean/large", Level: core.Full, H: diskclean.Large},
		{Method: "POST", Path: "/api/clean/large/scan", Level: core.Full, H: diskclean.LargeScan},
		{Method: "GET", Path: "/api/clean/installers", Level: core.Full, H: diskclean.Installers},
		{Method: "POST", Path: "/api/clean/installers/trash", Level: core.Full, H: diskclean.InstallersTrash},
		{Method: "GET", Path: "/api/clean/history", Level: core.Full, H: diskclean.History},
		{Method: "GET", Path: "/api/clean/whitelist", Level: core.Full, H: diskclean.Whitelist},
		{Method: "POST", Path: "/api/clean/whitelist", Level: core.Full, H: diskclean.Protect},
		{Method: "GET", Path: "/api/mem", Level: core.Full, H: diskclean.Mem},
		{Method: "POST", Path: "/api/exposure/allow", Level: core.Full, H: exposure.Change(true)},
		{Method: "POST", Path: "/api/exposure/revoke", Level: core.Full, H: exposure.Change(false)},
		{Method: "POST", Path: "/api/hw/thresholds", Level: core.Full, H: hardware.ThresholdsSet},
		{Method: "GET", Path: "/api/netmon", Level: core.Full, H: netmon.Handler},
		{Method: "GET", Path: "/api/notify", Level: core.Full, H: overview.NotifyGet},
		{Method: "POST", Path: "/api/notify", Level: core.Full, H: overview.NotifySet},
		{Method: "POST", Path: "/api/notify/test", Level: core.Full, H: overview.NotifyTest},
		{Method: "GET", Path: "/api/notify/weekly", Level: core.Full, H: overview.WeeklyGet},
		{Method: "POST", Path: "/api/notify/weekly", Level: core.Full, H: overview.WeeklySet},
		{Method: "POST", Path: "/api/notify/weekly/send", Level: core.Full, H: overview.WeeklySendNow},
		{Method: "POST", Path: "/api/notify/telegram", Level: core.Full, H: overview.TelegramSet},
		{Method: "POST", Path: "/api/notify/telegram/chats", Level: core.Full, H: overview.TelegramChats},
		{Method: "POST", Path: "/api/notify/telegram/test", Level: core.Full, H: overview.TelegramTest},
		{Method: "GET", Path: "/api/system", Level: core.Full, H: system.System},
		{Method: "GET", Path: "/api/php", Level: core.Full, H: phpruntime.PHPList},
		{Method: "GET", Path: "/api/php/default", Level: core.Full, H: phpruntime.PHPDefaultGet},
		{Method: "POST", Path: "/api/php/default", Level: core.Full, H: phpruntime.PHPDefaultSet},
		{Method: "POST", Path: "/api/php/{version}/install", Level: core.Full, H: phpruntime.PHPInstall},
		{Method: "POST", Path: "/api/php/{version}/remove", Level: core.Full, H: phpruntime.PHPRemove},
		{Method: "GET", Path: "/api/runtime", Level: core.Full, H: phpruntime.RuntimeList},
		{Method: "POST", Path: "/api/runtime/{tool}/{version}/install", Level: core.Full, H: phpruntime.RuntimeInstall},
		{Method: "POST", Path: "/api/runtime/{tool}/{version}/use", Level: core.Full, H: phpruntime.RuntimeUse},
		{Method: "POST", Path: "/api/runtime/{tool}/{version}/remove", Level: core.Full, H: phpruntime.RuntimeRemove},
		{Method: "GET", Path: "/api/laravel", Level: core.Full, H: tasks.Laravel},
		{Method: "GET", Path: "/api/tasks/{kind}", Level: core.Full, H: tasks.TasksList},
		{Method: "POST", Path: "/api/tasks/{kind}", Level: core.Full, H: tasks.TaskAdd},
		{Method: "GET", Path: "/api/tasks/{kind}/{name}", Level: core.Full, H: tasks.TaskGet},
		{Method: "POST", Path: "/api/tasks/{kind}/{name}/edit", Level: core.Full, H: tasks.TaskEdit},
		{Method: "POST", Path: "/api/tasks/{kind}/{name}/restart", Level: core.Full, H: tasks.TaskRestart},
		{Method: "POST", Path: "/api/tasks/{kind}/{name}/disable", Level: core.Full, H: tasks.TaskDisable},
		{Method: "POST", Path: "/api/tasks/{kind}/{name}/enable", Level: core.Full, H: tasks.TaskEnable},
		{Method: "POST", Path: "/api/tasks/{kind}/{name}/remove", Level: core.Full, H: tasks.TaskRemove},
		{Method: "GET", Path: "/api/tasks/{kind}/{name}/logs", Level: core.Full, H: tasks.TaskLogs},
		{Method: "GET", Path: "/api/tasks/{kind}/{name}/runs", Level: core.Full, H: tasks.TaskRuns},
		{Method: "GET", Path: "/api/updates", Level: core.Full, H: updates.UpdatesCheck},
		{Method: "GET", Path: "/api/updates/self", Level: core.Full, H: updates.SelfGet},
		{Method: "GET", Path: "/api/updates/versions", Level: core.Full, H: updates.VersionsGet},
		{Method: "GET", Path: "/api/updates/plan", Level: core.Full, H: updates.UpdatesPlan},
		{Method: "GET", Path: "/api/updates/inventory", Level: core.Full, H: updates.UpdatesInventory},
		{Method: "POST", Path: "/api/updates/apply", Level: core.Full, H: updates.UpdatesApply},
		{Method: "GET", Path: "/api/updates/auto", Level: core.Full, H: updates.AutoGet},
		{Method: "POST", Path: "/api/updates/auto", Level: core.Full, H: updates.AutoSet},
		{Method: "POST", Path: "/api/updates/auto/ack", Level: core.Full, H: updates.AutoAck},
		{Method: "POST", Path: "/api/updates/pin", Level: core.Full, H: updates.UpdatesPin},
		{Method: "POST", Path: "/api/packages/remove/preview", Level: core.Full, H: updates.PackageRemovePreview},
		{Method: "POST", Path: "/api/packages/remove", Level: core.Full, H: updates.PackageRemove},
		{Method: "POST", Path: "/api/packages/autoremove/preview", Level: core.Full, H: updates.PackageAutoremovePreview},
		{Method: "POST", Path: "/api/packages/autoremove", Level: core.Full, H: updates.PackageAutoremove},
	}
}

func Handler(a *core.App) http.Handler {
	mux := http.NewServeMux()
	for _, rt := range Routes() {
		mux.HandleFunc(rt.Method+" "+rt.Path, a.Wrap(rt))
	}
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/api/") {
			core.SecHeaders(w)
			core.WriteJSON(w, 404, map[string]string{"error": "not found"})
			return
		}
		web.ServeStatic(a, w, r)
	})
	return mux
}
