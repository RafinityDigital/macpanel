package core

import (
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

// DefaultTLD is the default suffix of the local domain. The source of truth is the file <root>/server/tld (written by `macpanel domain set`).
const DefaultTLD = "lab"

// TLDRe: one to three lowercase labels (e.g. lab, test, home.arpa). The same as TLD_RE in cli/labcli/domain.py.
var TLDRe = regexp.MustCompile(`^[a-z]([a-z0-9-]{0,18}[a-z0-9])?(\.[a-z]([a-z0-9-]{0,18}[a-z0-9])?){0,2}\z`)

func readTLDFile(root, name string) string {
	b, err := os.ReadFile(filepath.Join(root, "server", name))
	if err != nil {
		return ""
	}
	v := strings.ToLower(strings.TrimSpace(string(b)))
	if len(v) > 40 || !TLDRe.MatchString(v) {
		return ""
	}
	return v
}

// ReadTLD reads the suffix of the local domain in use; a missing file or invalid content falls back to "lab".
func ReadTLD(root string) string {
	if v := readTLDFile(root, "tld"); v != "" {
		return v
	}
	return DefaultTLD
}

// ActiveTLDs: the suffixes being served, the main one first. During a migration the old suffix (server/tld-old) is served as well.
func ActiveTLDs(root string) []string {
	out := []string{ReadTLD(root)}
	if old := readTLDFile(root, "tld-old"); old != "" && old != out[0] {
		out = append(out, old)
	}
	return out
}
