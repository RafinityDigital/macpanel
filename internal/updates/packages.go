package updates

import (
	"encoding/json"
	"net/http"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Remove Homebrew packages (System > Packages tab) and clean up orphaned libraries. The panel only validates the format and passes it on to `lab pkg`; lab
// repeats every eligibility check (used by MacPanel, pinned, used by another package, running service) when it runs.

// AutoremoveWord: the word the user types to confirm the cleanup of libraries.
const AutoremoveWord = "autoremove"

var (
	// fullNameRE: a name from the brew autoremove output, may have a tap prefix (owner/tap/name). Only for display.
	fullNameRE = regexp.MustCompile(`^([a-z0-9][a-z0-9_.-]{0,38}/[a-z0-9][a-z0-9_.-]{0,38}/)?[a-z0-9][a-z0-9@._+-]{0,59}$`)
	expectRE   = regexp.MustCompile(`^[0-9a-f]{12}$`)
	appIDRE    = regexp.MustCompile(`^[a-z0-9][a-z0-9.-]{0,30}$`)
	// brewLineRE: a Brewfile line that the preview shows (brew "x" / cask "x", options and comments allowed, no control characters).
	brewLineRE = regexp.MustCompile(`^(brew|cask)\s+"[A-Za-z0-9@._+/-]{1,120}"(\s*[,#][ -~]{0,120})?$|^(brew|cask)\s+'[A-Za-z0-9@._+/-]{1,120}'(\s*[,#][ -~]{0,120})?$`)
	blockOK    = map[string]bool{"": true, "missing": true, "protected": true, "runtime": true, "service": true, "lib": true, "pinned": true, "used": true, "auto": true, "running": true}
	protectOK  = map[string]bool{"": true, "catalog": true, "database": true, "runtime": true, "core": true, "docker": true, "tunnel": true, "deploy": true, "tools": true, "ext": true, "bundle": true, "code": true, "git": true}
)

// ValidPackage: a formula/cask name that may be passed on to lab (same as NAME_RE in lab pkg). "" when valid.
func ValidPackage(name string) string {
	if !formulaRE.MatchString(name) {
		return "nama paket tidak valid"
	}
	return ""
}

// sanitizeInv makes the action fields of an inventory row safe: a code outside the allowlist counts as locked, and a protected row is never "removable" even
// when the output of lab says otherwise (the UI shows a padlock).
func sanitizeInv(r *InvRow) {
	if !blockOK[r.Block] {
		r.Block = "protected"
	}
	if !protectOK[r.ProtectedReason] {
		r.ProtectedReason = "code"
	}
	if !appIDRE.MatchString(r.AppID) {
		r.AppID = ""
	}
	if r.ProtectedReason != "" && r.Block == "" {
		r.Block = "protected"
	}
	r.Removable = r.Removable && r.Block == "" && r.ProtectedReason == "" && (r.Kind == "tool" || (r.Kind == "app" && r.Cask))
}

// OrphanRow: one library in the preview.
type OrphanRow struct {
	Name            string `json:"name"`
	SizeKB          int64  `json:"size_kb"`
	ProtectedReason string `json:"protected_reason,omitempty"`
	Brewfile        bool   `json:"brewfile,omitempty"`
}

// RemovePlan: the result of `lab pkg remove <name> --dry-run --json`, already filtered.
type RemovePlan struct {
	Name            string      `json:"name"`
	Cask            bool        `json:"cask"`
	Kind            string      `json:"kind"`
	Version         string      `json:"version"`
	Eligible        bool        `json:"eligible"`
	Block           string      `json:"block"`
	ProtectedReason string      `json:"protected_reason"`
	UsedBy          []string    `json:"used_by"`
	SizeKB          int64       `json:"size_kb"`
	Orphans         []OrphanRow `json:"orphans"`
	Brewfile        []string    `json:"brewfile"`
	KeepsData       bool        `json:"keeps_data"`
	Command         string      `json:"command"`
	OtherKind       bool        `json:"other_kind"`
}

func orphanRows(in []OrphanRow) []OrphanRow {
	out := []OrphanRow{}
	for _, o := range in {
		if fullNameRE.MatchString(o.Name) && o.SizeKB >= 0 && len(out) < 200 {
			if !protectOK[o.ProtectedReason] {
				o.ProtectedReason = "code"
			}
			out = append(out, o)
		}
	}
	return out
}

// ParseRemovePlan reads the remove preview. Unknown formats are dropped; the name must be the same as the requested one.
func ParseRemovePlan(out, name string, cask bool) (RemovePlan, error) {
	var p RemovePlan
	if err := json.Unmarshal([]byte(out), &p); err != nil {
		return RemovePlan{}, err
	}
	p.Name, p.Cask = name, cask
	if !invKindOK[p.Kind] && p.Kind != "service" {
		p.Kind = ""
	}
	if p.Version != "" && !verRE.MatchString(p.Version) {
		p.Version = ""
	}
	if !blockOK[p.Block] {
		p.Block = "protected"
	}
	if !protectOK[p.ProtectedReason] {
		p.ProtectedReason = "code"
	}
	p.Eligible = p.Eligible && p.Block == "" && p.ProtectedReason == ""
	p.UsedBy = append([]string{}, names(p.UsedBy)...)
	if p.SizeKB < 0 {
		p.SizeKB = 0
	}
	p.Orphans = orphanRows(p.Orphans)
	lines := []string{}
	for _, l := range p.Brewfile {
		if brewLineRE.MatchString(l) && len(lines) < 10 {
			lines = append(lines, l)
		}
	}
	p.Brewfile = lines
	// The command is rebuilt from the validated name, not passed on from the output.
	p.Command = "brew uninstall --formula " + name
	if cask {
		p.Command = "brew uninstall --cask " + name
	}
	return p, nil
}

// AutoremovePlan: the result of `lab pkg autoremove --dry-run --json`, already filtered.
type AutoremovePlan struct {
	Items    []OrphanRow `json:"items"`
	TotalKB  int64       `json:"total_kb"`
	Blocked  []string    `json:"blocked"`
	Affected []string    `json:"affected"`
	Expect   string      `json:"expect"`
	OK       bool        `json:"ok"`
}

// ParseAutoremovePlan reads the autoremove preview. A protected row always goes into Blocked (lab refuses to run it as well).
func ParseAutoremovePlan(out string) (AutoremovePlan, error) {
	var raw AutoremovePlan
	if err := json.Unmarshal([]byte(out), &raw); err != nil {
		return AutoremovePlan{}, err
	}
	p := AutoremovePlan{Items: orphanRows(raw.Items), Blocked: []string{}, Affected: append([]string{}, names(raw.Affected)...), OK: raw.OK}
	for _, it := range p.Items {
		p.TotalKB += it.SizeKB
		if it.ProtectedReason != "" {
			p.Blocked = append(p.Blocked, it.Name)
		}
	}
	if expectRE.MatchString(raw.Expect) {
		p.Expect = raw.Expect
	}
	return p, nil
}

// jsonPart: the output of lab from the first curly brace on (Homebrew sometimes prints other lines first).
func jsonPart(out string) string {
	if i := strings.Index(out, "{"); i >= 0 {
		return out[i:]
	}
	return out
}

func labError(res core.Result, fallback string) string {
	msg := strings.TrimSpace(core.Scrub(res.Out))
	if i := strings.LastIndex(msg, "lab: "); i >= 0 {
		msg = msg[i+5:]
	}
	if len(msg) > 300 || msg == "" {
		msg = fallback
	}
	return msg
}

type pkgIn struct {
	Name string `json:"name"`
	Cask bool   `json:"cask"`
}

func pkgArgs(name string, cask bool, tail ...string) []string {
	args := []string{"pkg", "remove", name}
	if cask {
		args = append(args, "--cask")
	}
	return append(args, tail...)
}

// PackageRemovePreview: the plan for removing one package (read-only; POST so that read-only accounts are rejected and CSRF applies).
func PackageRemovePreview(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in pkgIn
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if msg := ValidPackage(in.Name); msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	res := a.RunLabTimeout(pkgArgs(in.Name, in.Cask, "--dry-run", "--json"), "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 422, labError(res, "gagal menyusun rencana"))
		return
	}
	p, err := ParseRemovePlan(jsonPart(res.Out), in.Name, in.Cask)
	if err != nil {
		core.WriteError(w, 502, "keluaran lab pkg remove bukan JSON")
		return
	}
	core.WriteJSON(w, 200, p)
}

// PackageRemove: remove one CLI tool or Mac app as a job. Confirmed by typing the name + the password again; lab repeats every check.
func PackageRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Name    string `json:"name"`
		Cask    bool   `json:"cask"`
		Confirm string `json:"confirm"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if msg := ValidPackage(in.Name); msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	if in.Confirm != in.Name {
		core.WriteError(w, 400, "ketik ulang nama paket untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	detail := in.Name
	if in.Cask {
		detail += " (cask)"
	}
	after := func() { packagesChanged(a, change{removed: in.Name, cask: in.Cask}) }
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "pkg_remove", detail, pkgArgs(in.Name, in.Cask, "--yes"), "", after))
}

// PackageAutoremovePreview: the libraries that brew autoremove would remove (read-only).
func PackageAutoremovePreview(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	res := a.RunLabTimeout([]string{"pkg", "autoremove", "--dry-run", "--json"}, "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 422, labError(res, "gagal membaca pustaka tak terpakai"))
		return
	}
	p, err := ParseAutoremovePlan(jsonPart(res.Out))
	if err != nil {
		core.WriteError(w, 502, "keluaran lab pkg autoremove bukan JSON")
		return
	}
	core.WriteJSON(w, 200, p)
}

// PackageAutoremove: run brew autoremove as a job. Expect = the code of the list from the preview; lab refuses when the list has changed or contains a package
// that MacPanel uses.
func PackageAutoremove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Confirm string `json:"confirm"`
		Expect  string `json:"expect"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !expectRE.MatchString(in.Expect) {
		core.WriteError(w, 400, "buka pratinjau dulu")
		return
	}
	if in.Confirm != AutoremoveWord {
		core.WriteError(w, 400, "ketik "+AutoremoveWord+" untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	after := func() { packagesChanged(a, change{orphans: true}) }
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "pkg_autoremove", in.Expect, []string{"pkg", "autoremove", "--yes", "--expect", in.Expect}, "", after))
}
