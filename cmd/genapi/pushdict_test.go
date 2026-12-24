package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeDict(t *testing.T, files map[string]string) string {
	t.Helper()
	dir := t.TempDir()
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte("const x: Record<string, string> = {\n"+body+"};\n\nexport default x;\n"), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	return dir
}

// reasons: alasan yang wajib ada supaya kamus tiruan lengkap.
func reasons() string {
	var b strings.Builder
	for _, k := range pushReasonKeys {
		b.WriteString("  \"" + k + "\": \"x\",\n")
	}
	return b.String()
}

func TestPushDictFollowsTheUIDictionary(t *testing.T) {
	id := map[string]string{
		"a.id.ts": "  \"alert.x.t\": \"Judul \\\"{name}\\\"\",\n  \"nav.x\": \"tidak dipakai\",\n" + reasons(), "a.en.ts": "  \"alert.x.t\": \"Title \\\"{name}\\\"\",\n  \"nav.x\": \"unused\",\n" + reasons(),
		"b.id.ts": "  \"push.y\": \"suhu °C\",\n", "b.en.ts": "  \"push.y\": \"temp °C\",\n",
	}
	out, err := pushDict(writeDict(t, id))
	if err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{"DO NOT EDIT", `"Title \"{name}\""`, `"Judul \"{name}\""`, `"temp °C"`} {
		if !strings.Contains(string(out), want) {
			t.Errorf("%s tidak ada:\n%s", want, out)
		}
	}
	if strings.Contains(string(out), "nav.x") {
		t.Error("kunci yang tidak dipakai pesan ponsel tidak perlu ikut")
	}
	id["b.en.ts"] = "  \"push.y\": \"temperature °C\",\n"
	if again, err := pushDict(writeDict(t, id)); err != nil || string(again) == string(out) {
		t.Errorf("kamus berubah tetapi tabelnya sama (%v)", err)
	}
}

// Bentuk yang tidak terbaca harus menggagalkan generator, bukan hilang diam-diam dari pesan.
func TestPushDictRefusesWhatItCannotRead(t *testing.T) {
	base := func() map[string]string {
		return map[string]string{"a.id.ts": "  \"alert.x.t\": \"a\",\n" + reasons(), "a.en.ts": "  \"alert.x.t\": \"b\",\n" + reasons()}
	}
	for name, change := range map[string]func(map[string]string){
		"baris bersambung":  func(m map[string]string) { m["a.en.ts"] = "  \"alert.x.t\":\n    \"b\",\n" + reasons() },
		"kunci hanya di id": func(m map[string]string) { m["b.id.ts"] = "  \"push.z\": \"z\",\n"; m["b.en.ts"] = "" },
		"kunci ganda":       func(m map[string]string) { m["b.en.ts"] = "  \"alert.x.t\": \"c\",\n" },
		"alasan hilang": func(m map[string]string) {
			m["a.id.ts"] = "  \"alert.x.t\": \"a\",\n"
			m["a.en.ts"] = "  \"alert.x.t\": \"b\",\n"
		},
		"tidak ada berkas sama sekali": func(m map[string]string) { clear(m) },
	} {
		m := base()
		change(m)
		if out, err := pushDict(writeDict(t, m)); err == nil {
			t.Errorf("%s: harus gagal, malah:\n%s", name, out)
		}
	}
}
