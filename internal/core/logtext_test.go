package core

import (
	"strings"
	"testing"
	"time"
)

func TestCleanLogMasksPerLine(t *testing.T) {
	in := strings.Join([]string{
		`{"password":"HUSH, never closed`,
		"the next line stays",
		`payload "{\"api_key\":\"HUSH\",\"n\":1}"`,
		`array('db_password' => 'HUSH', 'n' => 1)`,
		"\x1b[1;32mdone\x1b[0m https://bot:HUSH@git.contoh.example/x.git",
		`{"passed":true,"monkey":"banana"}`,
	}, "\n")
	got := CleanLog(in)
	if strings.Contains(got, "HUSH") || strings.Contains(got, "\x1b") {
		t.Fatalf("%s", got)
	}
	for _, keep := range []string{"\nthe next line stays\n", `\"n\":1`, "'n' => 1", "done https://bot:", "@git.contoh.example/x.git", `{"passed":true,"monkey":"banana"}`} {
		if !strings.Contains(got, keep) {
			t.Errorf("lost %q:\n%s", keep, got)
		}
	}
}

// Follow reads a log every 3 seconds: the largest output lab may return (MaxOutput) must not keep a core busy.
func TestCleanLogIsFastEnoughToFollow(t *testing.T) {
	line := `[2026-12-25 07:00:00] local.ERROR: failed {"user":{"id":7,"name":"budi"},"items":["a","b"],"exception":"[object] (QueryException(code: 2002))"}`
	in := strings.Repeat(line+"\n", MaxOutput/len(line))
	at := time.Now()
	CleanLog(in)
	if d := time.Since(at); d > 10*time.Second { // generous: slow CI runs this with the race detector
		t.Fatalf("%d bytes took %s", len(in), d)
	} else {
		t.Logf("%d bytes in %s", len(in), d)
	}
}
