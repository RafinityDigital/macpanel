package sites

import (
	"errors"
	"net/http"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// What an account with a role of its own may not change in the config of a site, also with the right to change that config. The folder decides which .env, log and deploy belong to the site, so moving it would open a project that
// no admin gave them; a port leads to any program on this Mac, and a name outside the local suffix to the internet. What an admin put there stays usable.

var errOperatorKind = errors.New("jenis situs ini hanya bisa diganti admin. Minta admin menggantinya")

// Lines that are read from the text of a config without parsing it, here (siteInfo) and in cli/labcli, where a carriage return ends a line as well. The first one
// counts, also inside a quoted text. cliRootRE is ROOT_RE of cli/labcli/siteroots.py: it passes over a line that rootRE takes.
var (
	cliRootRE  = regexp.MustCompile(`(?m)^\s*root\s+([^;\s]+);`)
	anyProxyRE = regexp.MustCompile(`proxy_pass\s+http://127\.0\.0\.1:(\d+)`)
)

// confUse is where a config leads to. The key is what is compared, the value is how the config writes it.
type confUse struct {
	main   map[string]string // the project folders that MacPanel can take for the one of the site
	places map[string]string // every project folder and port, in any block
	names  map[string]string // names outside the local suffix
}

func usesOf(a *core.App, name, conf string) confUse {
	u := confUse{main: map[string]string{}, places: map[string]string{}, names: map[string]string{}}
	folder := func(to map[string]string, p string) {
		p = strings.Trim(strings.TrimSpace(p), `"'`)
		if real, err := a.UnderDev(p); err == nil {
			to["folder "+projectDir(a, real)] = p
		} else {
			to["folder "+p] = p // gone, or not written as a path
		}
	}
	host := name + "." + a.TLD
	known := func(n string) {
		if n = strings.Trim(n, `"'`); n != "" && n != host && n != "*."+host && !aliasOK(a, n) {
			u.names[n] = n
		}
	}

	lines := strings.ReplaceAll(conf, "\r", "\n")
	if s := siteInfo(a, name, conf); s.Target != "" && !core.NumRE.MatchString(s.Target) {
		folder(u.main, s.Target)
		folder(u.places, s.Target) // the folder of an Apache site is not in this config
	}
	for _, re := range []*regexp.Regexp{rootRE, cliRootRE} {
		for i, m := range re.FindAllStringSubmatch(lines, -1) {
			if i == 0 {
				folder(u.main, m[1])
			}
			folder(u.places, m[1])
		}
	}
	for _, m := range anyProxyRE.FindAllStringSubmatch(lines, -1) {
		u.places["port "+m[1]] = m[1]
	}
	for _, m := range serverNameRE.FindAllStringSubmatch(lines, -1) {
		for _, n := range strings.Fields(m[1]) {
			known(n)
		}
	}

	top, err := parseNginx(conf)
	if err != nil { // the old config of a site may hold what the editor does not accept; then only the lines above count
		return u
	}
	var walk func([]*Dir)
	walk = func(ds []*Dir) {
		for _, d := range ds {
			arg := strings.Join(d.Args, " ")
			switch d.Name {
			case "root", "alias":
				folder(u.places, arg)
			case "proxy_pass":
				if m := proxyPassOK.FindStringSubmatch(arg); m != nil {
					u.places["port "+m[1]] = m[1]
				} else {
					u.places["address "+arg] = arg
				}
			case "fastcgi_pass": // the version is free, and CheckConf allows only the sockets of PHP
				if phpSockOK.MatchString(arg) {
					u.places["php"] = "PHP"
				} else {
					u.places["address "+arg] = arg
				}
			case "server_name":
				for _, n := range d.Args {
					known(n)
				}
			}
			walk(d.Block)
		}
	}
	walk(top)
	return u
}

// notIn gives something of now that is not in was.
func notIn(now, was map[string]string) (string, bool) {
	for _, k := range core.SortedKeys(now) {
		if _, ok := was[k]; !ok {
			return now[k], true
		}
	}
	return "", false
}

// operatorConf refuses a config with which a limited account would take the site somewhere else than was, the one in effect. An admin may do that.
func operatorConf(a *core.App, ss *store.Session, name, was, now string) error {
	if !ss.Limited() {
		return nil
	}
	if siteInfo(a, name, was).Mode != siteInfo(a, name, now).Mode {
		return errOperatorKind
	}
	old, use := usesOf(a, name, was), usesOf(a, name, now)
	what, moved := notIn(use.places, old.places)
	if !moved {
		what, moved = notIn(use.main, old.main)
	}
	if moved {
		return errors.New(store.Clean(what, 200) + ": folder dan port situs ini hanya bisa diganti admin. Minta admin menggantinya")
	}
	if n, added := notIn(use.names, old.names); added {
		return errors.New("domain " + store.Clean(n, 200) + " di luar akhiran lokal, jadi hanya bisa ditambahkan admin. Minta admin menambahkannya")
	}
	return nil
}

// operatorConfOK is operatorConf for a handler: it answers 403 by itself when it returns false.
func operatorConfOK(a *core.App, w http.ResponseWriter, ss *store.Session, name, was, now string) bool {
	if err := operatorConf(a, ss, name, was, now); err != nil {
		core.WriteError(w, 403, err.Error())
		return false
	}
	return true
}
