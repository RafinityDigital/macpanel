package overview

import (
	"encoding/json"
	"testing"
)

// Regression: an empty list must become "[]". An earlier version used append([]Alert(nil), ...) and produced "null", which blanked the whole UI.
func TestNonNilGivesEmptyArrayNotNull(t *testing.T) {
	for name, in := range map[string][]Alert{"nil": nil, "kosong": {}} {
		b, _ := json.Marshal(map[string]any{"alerts": nonNil(in)})
		if string(b) != `{"alerts":[]}` {
			t.Errorf("%s: %s", name, b)
		}
	}
	src := []Alert{{ID: "a", Level: "bad"}}
	out := nonNil(src)
	out[0].ID = "diubah"
	if src[0].ID != "a" {
		t.Error("the result should be a copy, not the same slice (the alert cache must not change with it)")
	}
}
