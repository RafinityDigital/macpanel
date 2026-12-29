package menubar

import (
	"bytes"
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

// menubar/Tests/summary.json is what the Swift side is tested with: every field of it has to exist here, and the other way around.
func TestTheSampleOfTheAppHasTheShapeOfTheSummary(t *testing.T) {
	b, err := os.ReadFile("../../menubar/Tests/summary.json")
	if err != nil {
		t.Fatal(err)
	}
	d := json.NewDecoder(bytes.NewReader(b))
	d.DisallowUnknownFields()
	var s Summary
	if err := d.Decode(&s); err != nil {
		t.Fatal(err)
	}
	if s.API != API {
		t.Errorf("api %d, want %d", s.API, API)
	}
	again, err := json.Marshal(s)
	if err != nil {
		t.Fatal(err)
	}
	var want, got any
	if json.Unmarshal(b, &want) != nil || json.Unmarshal(again, &got) != nil || !reflect.DeepEqual(want, got) {
		t.Errorf("a field is missing in the sample:\n%s", again)
	}
}
