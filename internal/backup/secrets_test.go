package backup

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
)

// The same examples are used by cli/tests/test_backupdest.py and ui/src/features/backup/ageKey.test.ts: the three checkers must agree.
func TestRecipientProblem(t *testing.T) {
	b, err := os.ReadFile("testdata/recipients.json")
	if err != nil {
		t.Fatal(err)
	}
	var rows []struct{ What, Key, Problem string }
	if err := json.Unmarshal(b, &rows); err != nil || len(rows) < 20 {
		t.Fatalf("examples not readable: %v, %d rows", err, len(rows))
	}
	says := map[string]string{"private": "itu kunci privat", "shape": "tidak dikenali", "broken": "tidak utuh"}
	for _, r := range rows {
		got := recipientProblem(r.Key)
		if r.Problem == "" && got != "" || r.Problem != "" && !strings.Contains(got, says[r.Problem]) {
			t.Errorf("%s: want %q, got %q", r.What, r.Problem, got)
		}
		if strings.Contains(strings.ToUpper(got), "QQQQ") {
			t.Errorf("%s: the reason contains the key: %q", r.What, got)
		}
	}
}
