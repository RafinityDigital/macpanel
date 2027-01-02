package core

import (
	"net/http"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// What an operator may call. Everything that is not here is refused, so a new route is closed to operators until somebody decides otherwise.
// "own": only about the own account, or filtered by the handler. "site": {name} is one of their sites. "db": {engine}/{name} is one of their databases.
var operatorRoutes = map[string]string{
	"POST /api/auth/logout": "own", "POST /api/auth/stepup": "own", "GET /api/me": "own", "GET /api/me/2fa": "own", "POST /api/me/2fa/setup": "own",
	"POST /api/me/2fa/enable": "own", "POST /api/me/2fa/disable": "own", "POST /api/me/lang": "own", "POST /api/me/profile": "own", "POST /api/me/password": "own",
	"GET /api/me/devices": "own", "POST /api/me/devices/revoke": "own", "GET /api/me/sessions": "own", "POST /api/me/sessions/revoke": "own",
	"POST /api/me/sessions/revoke-others": "own", "GET /api/security/logins": "own", "GET /api/security/new-logins": "own",
	"POST /api/security/new-logins/ack": "own", "GET /api/docs": "own", "GET /api/jobs/active": "own", "GET /api/jobs/{id}": "own",
	"GET /api/sites": "own", "GET /api/uptime": "own", "GET /api/db": "own", "GET /api/db/sizes": "own", "GET /api/php": "own",

	"GET /api/sites/{name}/folder": "site", "GET /api/sites/{name}/settings": "site", "POST /api/sites/{name}/settings": "site",
	"GET /api/sites/{name}/config": "site", "POST /api/sites/{name}/config": "site", "POST /api/sites/{name}/restore": "site",
	"GET /api/sites/{name}/ssl": "site", "POST /api/sites/{name}/ssl/renew": "site", "GET /api/sites/{name}/logs": "site",
	"GET /api/sites/{name}/stats": "site", "GET /api/sites/{name}/traffic": "site", "GET /api/sites/{name}/uptime": "site",
	"GET /api/sites/{name}/pages": "site", "POST /api/sites/{name}/pages": "site", "POST /api/sites/{name}/maintenance": "site",
	"GET /api/sites/{name}/auth": "site", "POST /api/sites/{name}/auth/users": "site", "POST /api/sites/{name}/auth/users/{user}/remove": "site",
	"GET /api/sites/{name}/env": "site", "GET /api/sites/{name}/env/keys": "site", "POST /api/sites/{name}/env": "site", "POST /api/sites/{name}/{action}": "site",
	"GET /api/sites/{name}/deploy": "site", "POST /api/sites/{name}/deploy": "site", "GET /api/sites/{name}/deploy/history": "site",
	"POST /api/sites/{name}/deploy/rollback": "site", "GET /api/sites/{name}/laravel": "site", "POST /api/sites/{name}/laravel": "site",
	"GET /api/sites/{name}/hook": "site", "POST /api/sites/{name}/hook": "site", "POST /api/sites/{name}/hook/remove": "site",
	// {name} is the parent in the first five and the copy in the others; the access to a copy comes from its parent (copyAccess).
	"GET /api/sites/{name}/previews": "site", "GET /api/sites/{name}/previews/check": "site", "GET /api/sites/{name}/previews/branches": "site",
	"POST /api/sites/{name}/previews": "site", "POST /api/sites/{name}/previews/settings": "site",
	"POST /api/sites/{name}/preview/update": "site", "POST /api/sites/{name}/preview/refill": "site",
	"POST /api/sites/{name}/preview/keep": "site", "POST /api/sites/{name}/preview/remove": "site",

	"POST /api/db/{engine}/{name}/dump": "db", "GET /api/db/{engine}/{name}/dumps": "db", "POST /api/db/{engine}/{name}/restore": "db",
	"POST /api/db/{engine}/{name}/upload": "db", "GET /api/db/{engine}/{name}/users": "db", "POST /api/db/{engine}/{name}/passwd": "db",
	"POST /api/db/{engine}/{name}/creds": "db", "GET /api/db/{engine}/{name}/dbusers": "db", "POST /api/db/{engine}/{name}/dbusers": "db",
	"POST /api/db/{engine}/{name}/dbusers/{user}/passwd": "db", "POST /api/db/{engine}/{name}/dbusers/{user}/privs": "db",
	"POST /api/db/{engine}/{name}/dbusers/{user}/remove": "db",
}

// OperatorScope: "own", "site", "db", or "" when the route is closed to operators.
func OperatorScope(method, path string) string { return operatorRoutes[method+" "+path] }

func operatorMay(rt Route, r *http.Request, ss *store.Session) bool {
	switch OperatorScope(rt.Method, rt.Path) {
	case "own":
		return true
	case "site":
		name := r.PathValue("name")
		return !ProtectedSites[name] && ss.Access.Site(name)
	case "db":
		return ss.Access.DB(r.PathValue("engine"), r.PathValue("name"))
	}
	return false
}

// SeesSite and SeesDB filter the lists that every account can read.
func SeesSite(ss *store.Session, name string) bool {
	return ss.Role != store.RoleOperator || ss.Access.Site(name)
}

func SeesDB(ss *store.Session, engine, name string) bool {
	return ss.Role != store.RoleOperator || ss.Access.DB(engine, name)
}

// OnlyDBs: args of a command that looks up the name of a database in the project itself, where an operator can change it. For an operator they end with the databases
// that were picked for them, and lab refuses any other (cli/labcli/dbaccess.py); an empty list allows none.
func OnlyDBs(ss *store.Session, args ...string) []string {
	if ss.Role != store.RoleOperator {
		return args
	}
	return append(args, "--only-db", strings.Join(ss.Access.DBs, ","))
}

// SeesJob: an operator sees the jobs they started themselves, and what a push did to a copy of their site.
func SeesJob(ss *store.Session, j *store.JobRow) bool {
	if ss.Role != store.RoleOperator || j.User == ss.User {
		return true
	}
	act, rest, _ := strings.Cut(j.Action, " ")
	name, _, _ := strings.Cut(rest, " ")
	return j.User == "webhook" && act == CopyPush && ss.Access.Site(name)
}
