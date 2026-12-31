package traffic

import (
	"net/http"
	"slices"
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const maxBodyRule = 9_999_999

// bodyView is a site with what was found on it: how many kinds of input were refused, and how many would be.
type bodyView struct {
	bodySite
	Logged  int64 `json:"logged"` // seconds
	Would   int   `json:"would"`
	Blocked int   `json:"blocked"`
}

// WAFBody: GET /api/waf/body. Every site, and whether the program that checks the forms runs.
func WAFBody(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	s, ok := readBody(a)
	if !ok {
		core.WriteError(w, 502, "gagal membaca pemeriksaan isi formulir")
		return
	}
	bySite := map[string][]bodyRow{}
	rows, more, read := readFound(a, "", 0, bodyRows)
	for _, x := range rows {
		bySite[x.Site] = append(bySite[x.Site], x)
	}
	list := []bodyView{}
	for _, x := range s.Sites {
		v := bodyView{bodySite: x, Logged: bodyOf(a).logged(a, x)}
		found, _, _ := groupBody(bySite[x.Site], x.Allow)
		for _, g := range found {
			switch g.Result {
			case "would":
				v.Would++
			case "block":
				v.Blocked++
			}
		}
		list = append(list, v)
	}
	core.WriteJSON(w, 200, map[string]any{"running": s.Running, "why": s.Why, "since": s.Since, "limit": s.Limit, "rules": s.Rules, "sites": list, "counts": s.Counts, "read": read, "more": more})
}

// WAFBodySite: GET /api/sites/{name}/waf/body. The setting of one site and what was found there; found is null when that cannot be read.
func WAFBodySite(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	s, ok := readBody(a)
	if !ok {
		core.WriteError(w, 502, "gagal membaca pemeriksaan isi formulir")
		return
	}
	x := s.site(name)
	site := map[string]any{"site": name, "mode": x.Mode, "chosen": x.Chosen, "public": x.Public, "profile": x.Profile, "allow": x.Allow, "logged": bodyOf(a).logged(a, x)}
	out := map[string]any{"running": s.Running, "why": s.Why, "limit": s.Limit, "rules": s.Rules, "site": site, "found": nil, "skipped": bodySkips{}, "more": false}
	if rows, more, ok := readFound(a, name, 0, bodyRows); ok {
		found, skipped, cut := groupBody(rows, x.Allow)
		for i := range found {
			found[i].Usual = found[i].Result != "low" && guardOf(a).count.usual(name, &found[i])
		}
		out["found"], out["skipped"], out["more"] = found, skipped, more || cut
	}
	core.WriteJSON(w, 200, out)
}

// WAFBodySet: POST /api/sites/{name}/waf/body {mode}.
func WAFBodySet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct{ Mode string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !slices.Contains(bodyModes, in.Mode) {
		core.WriteError(w, 400, "mode WAF: log, block, atau off")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "waf_body", in.Mode+" "+name, a.Mutate([]string{"waf", "body", "set", name, in.Mode}, ""))
}

// bodyEntry checks {rule, page, field}. The rule has to be there: without it (0) the whole page would no longer be checked.
func bodyEntry(w http.ResponseWriter, rule *int, page, field string) (bodyAllow, bool) {
	switch {
	case rule == nil || *rule < 0 || *rule > maxBodyRule:
		core.WriteError(w, 400, "rule: nomor aturan, atau 0 untuk seluruh isi halaman")
	case !bodyPageOK(page):
		core.WriteError(w, 400, "alamat halaman diawali / dan tanpa tanda tanya; tanda * hanya boleh di akhir")
	case field != "" && !bodyFieldRE.MatchString(field):
		core.WriteError(w, 400, "nama kolom: paling banyak 60 huruf, angka, atau tanda _ . - [ ]")
	default:
		return bodyAllow{*rule, page, field}, true
	}
	return bodyAllow{}, false
}

// bodyChange runs allow or revoke. Like the block list it does not wait for a long job: a visitor who is refused by mistake must not stay out until an update
// is done.
func bodyChange(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, verb, action, name string, x bodyAllow) {
	args, detail := []string{"waf", "body", verb, name, "--page=" + x.Page}, name+" "+x.Page
	if x.Rule != 0 {
		n := strconv.Itoa(x.Rule)
		args, detail = append(args, "--rule", n), detail+" rule="+n
	}
	if x.Field != "" {
		args, detail = append(args, "--field="+x.Field), detail+" field="+x.Field
	}
	res := a.MutateSoon(args, "")
	if verb == "allow" && res.Code == 0 { // before the next look: nobody may be blocked for it any more
		guardOf(a).count.excuse(name, []bodyAllow{x})
	}
	a.Record(w, ss, a.ClientIP(r), action, detail, res)
}

// WAFBodyAllow: POST /api/sites/{name}/waf/body/allow {rule, page, field}. That rule no longer looks at that field of that page.
func WAFBodyAllow(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		Rule        *int
		Page, Field string
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	x, ok := bodyEntry(w, in.Rule, in.Page, in.Field)
	if !ok {
		return
	}
	if x.Rule == 0 && x.Field != "" {
		core.WriteError(w, 400, "rule 0 berlaku untuk seluruh isi halaman, jadi kolomnya harus kosong")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	bodyChange(a, w, r, ss, "allow", "waf_body_allow", name, x)
}

// WAFBodyRevoke: POST /api/sites/{name}/waf/body/revoke {rule, page, field}. It is checked again.
func WAFBodyRevoke(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		Rule        *int
		Page, Field string
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	x, ok := bodyEntry(w, in.Rule, in.Page, in.Field)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	bodyChange(a, w, r, ss, "revoke", "waf_body_revoke", name, x)
}
