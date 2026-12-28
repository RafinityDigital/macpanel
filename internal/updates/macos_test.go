package updates

import "testing"

func TestParseCheckMacOS(t *testing.T) {
	c, err := ParseCheck(`{"items":[],"macos":{"version":"27.3","checked":5,"updates":[{"name":"macOS 27.3.1","version":"27.3.1"},{"name":"<img>","version":"1"},{"name":"x","version":"1;2"}]}}`)
	if err != nil || c.MacOS == nil || c.MacOS.Version != "27.3" || c.MacOS.Checked != 5 {
		t.Fatalf("%+v %v", c.MacOS, err)
	}
	if len(c.MacOS.Updates) != 1 || c.MacOS.Updates[0].Name != "macOS 27.3.1" {
		t.Fatalf("only valid rows may get through: %+v", c.MacOS.Updates)
	}
	for _, in := range []string{`{"items":[]}`, `{"items":[],"macos":null}`, `{"items":[],"macos":{"version":"$(x)","updates":[]}}`} {
		if c, err := ParseCheck(in); err != nil || c.MacOS != nil {
			t.Fatalf("%s: %+v %v", in, c.MacOS, err)
		}
	}
}
