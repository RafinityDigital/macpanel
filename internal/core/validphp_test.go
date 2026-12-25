package core

import "testing"

func TestValidPHP(t *testing.T) {
	for _, v := range []string{"8.2", "8.3", "8.5", "8.6", "8.7", "8.10", "8.99", "9.0", "9.12"} {
		if !ValidPHP(v) {
			t.Errorf("%q should be valid", v)
		}
	}
	for _, v := range []string{"", "8", "8.", ".5", "8.1", "7.4", "8.0", "8.100", "08.5", "8.5.1", "8.5 ", " 8.5", "8,5", "8.5;id", "../8.5", "8.5\n", "a.b", "-8.5", "10.0", "8.2.0", "8.x", "８.５"} {
		if ValidPHP(v) {
			t.Errorf("%q should be rejected", v)
		}
	}
}
