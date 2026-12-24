package core

import (
	"net/http/httptest"
	"strings"
	"testing"
)

// Agen dan skrip tidak punya skema isian; "bad request" saja tidak memberi tahu kunci mana yang salah ketik.
func TestDecodeSaysWhichFieldIsWrong(t *testing.T) {
	for body, want := range map[string]string{
		`{"nama":"blog"}`:           `unknown field \"nama\"`,
		`{"days":"sembilan-puluh"}`: `field \"days\" must be int`,
		`{"tags":"a"}`:              `field \"tags\" must be []string`,
		``:                          `empty body`,
		`{"name":"x",}`:             `not a valid JSON object`,
		`["x"]`:                     `not a valid JSON object`,
		`{"name":"` + strings.Repeat("x", MaxBodySize) + `"}`: `body larger than 8192 bytes`,
	} {
		var in struct {
			Name string
			Days int
			Tags []string
		}
		w := httptest.NewRecorder()
		if DecodeJSON(w, httptest.NewRequest("POST", "/", strings.NewReader(body)), &in) {
			t.Errorf("%.40s seharusnya ditolak", body)
			continue
		}
		got := w.Body.String()
		if !strings.Contains(got, want) || !strings.Contains(got, `"code":"err.core.bad_request"`) {
			t.Errorf("%.40s: %s", body, got)
		}
		if strings.Contains(got, "sembilan-puluh") {
			t.Errorf("nilai isian ikut di jawaban: %s", got)
		}
	}
}
