package core

import "strings"

// headerEngine recognizes the section headings of `macpanel db list`, with or without a version number ("MariaDB:", "MariaDB 11.8:", "PostgreSQL 17:"); versions are
// deliberately not hardcoded.
func headerEngine(t string) string {
	name := strings.TrimSuffix(t, ":")
	if i := strings.IndexByte(name, ' '); i > 0 {
		name = name[:i]
	}
	switch name {
	case "MariaDB":
		return "mariadb"
	case "MySQL":
		return "mysql"
	case "PostgreSQL":
		return "pgsql"
	}
	return ""
}

func ParseDBList(out string) map[string][]string {
	res := map[string][]string{"mariadb": {}, "mysql": {}, "pgsql": {}}
	cur := ""
	for _, ln := range strings.Split(out, "\n") {
		switch t := strings.TrimSpace(ln); {
		case strings.HasSuffix(t, ":") && headerEngine(t) != "":
			cur = headerEngine(t)
		case t != "" && t != "(kosong)" && cur != "" && DbRE.MatchString(t):
			res[cur] = append(res[cur], t)
		}
	}
	return res
}

// SystemDBs are the databases/accounts of the server itself; the panel must not drop or dump them (lab refuses too).
var SystemDBs = map[string]bool{"dev": true, "postgres": true, "template0": true, "template1": true, "mysql": true, "sys": true, "root": true, "admin": true, "information_schema": true, "performance_schema": true}

// ProjectDB: a database of a project, not of the server itself.
func ProjectDB(name string) bool { return DbRE.MatchString(name) && !SystemDBs[name] }
