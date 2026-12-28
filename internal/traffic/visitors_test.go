package traffic

import "testing"

// The same table is in cli/tests/test_waf.py, where a real nginx answers, and in Waf.test.tsx.
func TestTheDecisionForASiteWinsThere(t *testing.T) {
	rules := listRules([]any{
		map[string]any{"ip": "203.0.113.7", "act": "deny", "sites": []any{}},
		map[string]any{"ip": "203.0.113.7", "act": "allow", "sites": []any{"toko"}},
		map[string]any{"ip": "198.51.100.0/24", "act": "deny", "sites": []any{"toko"}},
		map[string]any{"ip": "198.51.100.7", "act": "allow", "sites": []any{}},
	})
	for _, c := range []struct{ ip, site, want string }{
		{"203.0.113.7", "toko", "allow"}, {"203.0.113.7", "blog", "deny"},
		{"198.51.100.7", "toko", "deny"}, {"198.51.100.7", "blog", "allow"},
		{"198.51.100.8", "toko", "deny"}, {"198.51.100.8", "blog", ""},
	} {
		if got := verdict(rules, c.ip, []string{c.site}); got != c.want {
			t.Errorf("%s on %s: %q, want %q", c.ip, c.site, got, c.want)
		}
	}
	for _, c := range []struct {
		ip, want string
		sites    []string
	}{
		{"203.0.113.7", "mixed", []string{"blog", "toko", "blog"}}, {"203.0.113.7", "deny", []string{"arsip", "blog"}},
		{"198.51.100.8", "", []string{"blog", "toko"}}, {"198.51.100.8", "", []string{"toko", "blog"}}, {"203.0.113.7", "", nil},
	} {
		if got := verdict(rules, c.ip, c.sites); got != c.want {
			t.Errorf("%s on %v: %q, want %q", c.ip, c.sites, got, c.want)
		}
	}
}
