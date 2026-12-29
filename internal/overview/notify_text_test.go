package overview

import (
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/services"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/system"
)

// A new alert code without a sentence in the UI dictionary would send Indonesian text to a phone set to English.
func TestEveryAlertCodeHasAPhoneMessageInEveryLanguage(t *testing.T) {
	re := regexp.MustCompile(`"((?:disk|mem|svc|site|ssl|backup|vol|hw|net|warp|tun|exposure|login|autoupdate)\.[a-z]+(?:\.[a-z]+)*)"`)
	codes := map[string]bool{}
	for _, dir := range []string{".", "../hardware", "../netmon", "../exposure", "../auth", "../warp"} {
		files, _ := filepath.Glob(filepath.Join(dir, "*.go"))
		for _, f := range files {
			if strings.HasSuffix(f, "_test.go") || strings.HasSuffix(f, "_gen.go") {
				continue
			}
			b, err := os.ReadFile(f)
			if err != nil {
				t.Fatal(err)
			}
			for _, line := range strings.Split(string(b), "\n") {
				if strings.Contains(line, "sysctl") { // the name of a kernel variable, not an alert code
					continue
				}
				for _, m := range re.FindAllStringSubmatch(line, -1) {
					codes[m[1]] = true
				}
			}
		}
	}
	if len(codes) < 40 {
		t.Fatalf("the scan found too few codes (%d): did the pattern change?", len(codes))
	}
	if len(pushTexts) < 2 {
		t.Fatalf("bahasa: %d", len(pushTexts))
	}
	for lang, words := range pushTexts {
		for c := range codes {
			for _, k := range []string{"alert." + c + ".t", "alert." + c + ".d"} {
				if words[k] == "" {
					t.Errorf("%s: %s is missing; add it to the UI dictionary, then run make gen-api", lang, k)
				}
			}
		}
	}
}

// The values the server really produces fill in all {parts}, and no Indonesian sentence is left in the English text.
func TestRealAlertsRenderCompletely(t *testing.T) {
	days, now := 1, time.Unix(1_700_000_000, 0)
	list := ComputeAlerts(
		&system.SystemInfo{DiskTotal: 100, DiskFree: 5, Mem: 97, Volumes: []system.Volume{{Mount: "/Volumes/A", Name: "A", Total: 100, Used: 97, Free: 3, Smart: "Failing"}},
			Backup: &system.BackupInfo{At: now.Unix() - 40*3600, Offsite: &system.OffsiteInfo{Configured: true, Error: "salinan terakhir lebih dari 14 hari lalu"}}},
		[]services.ServiceInfo{{ID: "redis", Label: "Redis", Installed: true, State: "stopped"}},
		[]sites.SiteRow{{SiteInfo: sites.SiteInfo{Name: "toko", Host: "toko.lab"}, Enabled: true, HTTP: 502, SSLDays: &days}},
		now, true)
	if len(list) < 8 {
		t.Fatalf("too few examples: %d", len(list))
	}
	id := regexp.MustCompile(`(?i)\b(terpakai|sisa|hari|jam|lalu|berjalan|tidak|sudah|salinan|penuh|segera)\b`)
	for _, al := range list {
		for lang := range pushTexts {
			title, detail := alertText(lang, al.Code, al.Args, al.Title, al.Detail)
			if title == "" || detail == "" || strings.ContainsAny(title+detail, "{}") {
				t.Errorf("%s %s: %q %q", lang, al.Code, title, detail)
			}
			if lang == "en" && id.MatchString(title+" "+detail) {
				t.Errorf("%s is still in Indonesian: %q %q", al.Code, title, detail)
			}
		}
	}
	if _, d := alertText("en", "ssl.soon", map[string]any{"host": "a", "n": 1}, "", ""); d != "1 day left" {
		t.Errorf("singular form: %q", d)
	}
	if _, d := alertText("en", "ssl.soon", map[string]any{"host": "a", "n": 1.0}, "", ""); d != "1 day left" { // from stored JSON, a number is a float64
		t.Errorf("singular form from JSON: %q", d)
	}
}

// An unknown code or missing args: the complete text of the server is better than "{name}".
func TestAlertTextFallsBackToTheServerText(t *testing.T) {
	if a, b := alertText("en", "baru.sekali", nil, "Judul", "Isi"); a != "Judul" || b != "Isi" {
		t.Errorf("%q %q", a, b)
	}
	if a, b := alertText("en", "svc.down", map[string]any{"name": "Redis"}, "Redis tidak berjalan", "Status: stopped"); a != "Redis tidak berjalan" || b != "Status: stopped" {
		t.Errorf("%q %q", a, b)
	}
}

// The reason in {err} arrives as text (backup.sh, lab): recognized through the same dictionary, anything else stays as it is.
func TestReasonsInsideMessagesAreTranslated(t *testing.T) {
	for in, want := range map[string]string{
		"belum pernah tersalin":                           "never copied",
		"salinan terakhir lebih dari 14 hari lalu":        "14 days",
		"disk tujuan tidak terpasang atau salinan hilang": "not mounted",
		"disk /Volumes/Cadangan tidak terpasang":          "/Volumes/Cadangan",
		"verifikasi checksum di lokasi gagal":             "checksum",
		"folder macmini-backup tidak ada di /Volumes/A, jadi ini mungkin disk lain yang bernama sama. Bila disk ini benar: macpanel backup dest set --dir": "macmini-backup",
	} {
		_, got := alertText("en", "backup.offsite", map[string]any{"err": in}, "", "")
		if !strings.Contains(got, want) || strings.Contains(got, "tidak") || strings.Contains(got, "gagal") || strings.Contains(got, "lalu") {
			t.Errorf("%q -> %q", in, got)
		}
	}
	if _, got := alertText("en", "backup.offsite", map[string]any{"err": "rsync: broken pipe"}, "", ""); got != "rsync: broken pipe" {
		t.Errorf("unknown: %q", got)
	}
}

// The title is cut at 120 and the body at 400 characters when sent; the sentences must fit with their values filled in.
func TestPhoneMessagesFitTheLimits(t *testing.T) {
	for lang, words := range pushTexts {
		for k, v := range words {
			if strings.HasSuffix(k, ".t") && len([]rune(v)) > 80 {
				t.Errorf("%s %s: the title has %d characters", lang, k, len([]rune(v)))
			}
			if len([]rune(v)) > 330 {
				t.Errorf("%s %s: the body has %d characters", lang, k, len([]rune(v)))
			}
		}
	}
}
