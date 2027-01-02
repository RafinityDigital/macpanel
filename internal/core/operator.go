package core

import (
	"net/http"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// What a limited account (store.Session.Limited) may call, by the right that its role needs for it; "" needs none. A route that is not here is refused, so a new one
// is closed to every role until somebody decides otherwise. In two groups: one of the two rights is enough.
// "own": only about the own account, or filtered by the handler. "site": {name} is one of their sites. "db": {engine}/{name} is one of their databases.
// ui/src/operator.guard.test.ts reads these lines as text.
var operatorRoutes = map[store.Right]map[string]string{
	"": {
		"POST /api/auth/logout": "own", "POST /api/auth/stepup": "own", "GET /api/me": "own", "GET /api/me/2fa": "own", "POST /api/me/2fa/setup": "own",
		"POST /api/me/2fa/enable": "own", "POST /api/me/2fa/disable": "own", "POST /api/me/lang": "own", "POST /api/me/profile": "own", "POST /api/me/password": "own",
		"GET /api/me/devices": "own", "POST /api/me/devices/revoke": "own", "GET /api/me/sessions": "own", "POST /api/me/sessions/revoke": "own",
		"POST /api/me/sessions/revoke-others": "own", "GET /api/security/logins": "own", "GET /api/security/new-logins": "own",
		"POST /api/security/new-logins/ack": "own", "GET /api/docs": "own", "GET /api/jobs/active": "own", "GET /api/jobs/{id}": "own",
	},
	store.RightView: {
		"GET /api/sites": "own", "GET /api/uptime": "own",
		"GET /api/sites/{name}/folder": "site", "GET /api/sites/{name}/settings": "site", "GET /api/sites/{name}/logs": "site",
		"GET /api/sites/{name}/stats": "site", "GET /api/sites/{name}/traffic": "site", "GET /api/sites/{name}/uptime": "site",
	},
	store.RightConfig: {
		"GET /api/php": "own", "POST /api/sites/{name}/settings": "site",
		"GET /api/sites/{name}/config": "site", "POST /api/sites/{name}/config": "site", "POST /api/sites/{name}/restore": "site",
		"GET /api/sites/{name}/ssl": "site", "POST /api/sites/{name}/ssl/renew": "site",
		"GET /api/sites/{name}/pages": "site", "POST /api/sites/{name}/pages": "site", "POST /api/sites/{name}/maintenance": "site",
		"GET /api/sites/{name}/auth": "site", "POST /api/sites/{name}/auth/users": "site", "POST /api/sites/{name}/auth/users/{user}/remove": "site",
		"POST /api/sites/{name}/{action}": "site",
	},
	store.RightEnv: {
		"GET /api/sites/{name}/env": "site", "GET /api/sites/{name}/env/keys": "site", "POST /api/sites/{name}/env": "site",
	},
	store.RightDeploy: {
		"GET /api/sites/{name}/deploy": "site", "POST /api/sites/{name}/deploy": "site", "GET /api/sites/{name}/deploy/history": "site",
		"POST /api/sites/{name}/deploy/rollback": "site", "GET /api/sites/{name}/laravel": "site", "POST /api/sites/{name}/laravel": "site",
	},
	// {name} is the parent in the first five and the copy in the others; the access to a copy comes from its parent (copyAccess).
	store.RightCopies: {
		"GET /api/sites/{name}/previews": "site", "GET /api/sites/{name}/previews/check": "site", "GET /api/sites/{name}/previews/branches": "site",
		"POST /api/sites/{name}/previews": "site", "POST /api/sites/{name}/previews/settings": "site",
		"POST /api/sites/{name}/preview/update": "site", "POST /api/sites/{name}/preview/refill": "site",
		"POST /api/sites/{name}/preview/keep": "site", "POST /api/sites/{name}/preview/remove": "site",
	},
	store.RightHook: {
		"GET /api/sites/{name}/hook": "site", "POST /api/sites/{name}/hook": "site", "POST /api/sites/{name}/hook/remove": "site",
	},
	store.RightQueue: {
		"GET /api/sites/{name}/queue": "site", "POST /api/sites/{name}/queue": "site",
	},
	store.RightDBBackup: {
		"GET /api/db": "own", "GET /api/db/sizes": "own",
		"POST /api/db/{engine}/{name}/dump": "db", "GET /api/db/{engine}/{name}/dumps": "db", "POST /api/db/{engine}/{name}/restore": "db",
		"POST /api/db/{engine}/{name}/upload": "db",
	},
	store.RightDBUsers: {
		"GET /api/db": "own", "GET /api/db/sizes": "own",
		"GET /api/db/{engine}/{name}/users": "db", "POST /api/db/{engine}/{name}/passwd": "db", "POST /api/db/{engine}/{name}/creds": "db",
		"GET /api/db/{engine}/{name}/dbusers": "db", "POST /api/db/{engine}/{name}/dbusers": "db",
		"POST /api/db/{engine}/{name}/dbusers/{user}/passwd": "db", "POST /api/db/{engine}/{name}/dbusers/{user}/privs": "db",
		"POST /api/db/{engine}/{name}/dbusers/{user}/remove": "db",
	},
}

// OperatorScope: "own", "site", "db", or "" when no role opens the route.
func OperatorScope(method, path string) string {
	for _, routes := range operatorRoutes {
		if scope := routes[method+" "+path]; scope != "" {
			return scope
		}
	}
	return ""
}

// operatorMay: whether this limited account may make this request.
func operatorMay(rt Route, r *http.Request, ss *store.Session) bool {
	key, allowed := rt.Method+" "+rt.Path, false
	for right, routes := range operatorRoutes {
		allowed = allowed || routes[key] != "" && (right == "" || ss.Can(right))
	}
	if !allowed {
		return false
	}
	switch OperatorScope(rt.Method, rt.Path) {
	case "own":
		return true
	case "site":
		name := r.PathValue("name")
		return !ProtectedSites[name] && SeesSite(ss, name)
	case "db":
		return SeesDB(ss, r.PathValue("engine"), r.PathValue("name"))
	}
	return false
}

// SeesSite and SeesDB filter what every account can read. What was chosen for an account stays stored when its role loses the right to it, so both are looked at.
func SeesSite(ss *store.Session, name string) bool {
	return !ss.Limited() || ss.Can(store.RightView) && ss.Access.Site(name)
}

func SeesDB(ss *store.Session, engine, name string) bool {
	return !ss.Limited() || canDBs(ss) && ss.Access.DB(engine, name)
}

func canDBs(ss *store.Session) bool {
	return ss.Can(store.RightDBBackup) || ss.Can(store.RightDBUsers)
}

// SeesAllLogins: who signed in, and when and from where, is for an admin and for a role with that right. Everybody else sees only their own, and so does an API token
// below full.
func SeesAllLogins(ss *store.Session) bool {
	if ss.Via == "token" && ss.Scope != "full" {
		return false
	}
	return ss.Role == store.RoleAdmin || ss.Can(store.RightLogins)
}

// OnlyDBs: args of a command that looks up the name of a database in the project itself, where a limited account can change it. For such an account they end with the
// databases that were picked for it, and lab refuses any other (cli/labcli/dbaccess.py); an empty list allows none.
func OnlyDBs(ss *store.Session, args ...string) []string {
	if !ss.Limited() {
		return args
	}
	dbs := ""
	if canDBs(ss) {
		dbs = strings.Join(ss.Access.DBs, ",")
	}
	return append(args, "--only-db", dbs)
}

// SeesJob: a limited account sees the jobs it started itself, and what a push did to a copy of one of its sites.
func SeesJob(ss *store.Session, j *store.JobRow) bool {
	if !ss.Limited() || j.User == ss.User {
		return true
	}
	act, rest, _ := strings.Cut(j.Action, " ")
	name, _, _ := strings.Cut(rest, " ")
	return j.User == "webhook" && act == CopyPush && ss.Can(store.RightCopies) && SeesSite(ss, name)
}
