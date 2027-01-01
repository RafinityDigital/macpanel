package inspect

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

func TestTheSettingsAreTakenAsAgreed(t *testing.T) {
	c, err := parseConfig([]byte(`{"v": 1, "limit": 131072, "sites": {"toko": {"profile": "common", "allow": [{"rule": 941100, "page": "/tulisan/simpan", "field": "isi"}, {"rule": 0, "page": "/hook/github", "field": ""}]}}}`))
	if err != nil || c.Limit != MaxBody || len(c.Sites["toko"].Allow) != 2 {
		t.Fatalf("%v %+v", err, c)
	}
	for _, ok := range []string{
		`{"v":1,"limit":1,"sites":{}}`,
		`{"v":1,"limit":131072,"sites":{"a":{"profile":"wordpress","allow":[]},"a-1":{"profile":"common","allow":null}}}`,
		allowing(`{"rule":200002,"page":"/","field":""}`), allowing(`{"rule":948999,"page":"/a b/é*","field":"json.a[0].b-c_d"}`),
	} {
		if _, err := parseConfig([]byte(ok)); err != nil {
			t.Errorf("%s: %v", ok, err)
		}
	}
}

// testKey is made from a few letters, so that no scanner takes it for a real one.
var testKey = strings.Repeat("0a1b2c3d", 8)

// checking are settings with only the check page of toko.
func checking(key, since string) string {
	return `{"v":1,"limit":131072,"sites":{},"pass":{"toko":{"key":"` + key + `","since":` + since + `}}}`
}

func TestTheKeysOfTheCheckPageAreTakenAsAgreed(t *testing.T) {
	c, err := parseConfig([]byte(checking(testKey, "1798800000")))
	if err != nil || len(c.Pass) != 1 || c.Pass["toko"] != (checkPage{testKey, 1798800000}) {
		t.Errorf("%v %+v", err, c)
	}
	for _, none := range []string{"", `,"pass":{}`, `,"pass":null`} {
		if c, err := parseConfig([]byte(`{"v":1,"limit":1,"sites":{}` + none + `}`)); err != nil || len(c.Pass) != 0 {
			t.Errorf("%s: %v %+v", none, err, c)
		}
	}
}

// A wrong one refuses the whole file, like everything else in it, and the key is not in the message.
func TestKeysThatDoNotFitAreRefused(t *testing.T) {
	for bad, place := range map[string]string{
		checking("", "1"):                                                "pass.toko.key",
		checking(testKey[1:], "1"):                                       "pass.toko.key",
		checking(testKey+"0", "1"):                                       "pass.toko.key",
		checking(strings.ToUpper(testKey), "1"):                          "pass.toko.key", // nginx has it in small letters, and the text is what counts
		checking(testKey[1:]+"g", "1"):                                   "pass.toko.key",
		checking(testKey+`\n`, "1"):                                      "pass.toko.key",
		checking(testKey, "0"):                                           "pass.toko.since",
		checking(testKey, "-1"):                                          "pass.toko.since",
		checking(testKey, `"1"`):                                         "JSON",
		checking(testKey, "1.5"):                                         "JSON",
		checking(testKey, `1,"bits":1`):                                  "JSON",
		strings.Replace(checking(testKey, "1"), "toko", "Toko", 1):       "pass: a name",
		strings.Replace(checking(testKey, "1"), "toko", "toko|x", 1):     "pass: a name",
		strings.Replace(checking(testKey, "1"), `"sites"`, `"situs"`, 1): "JSON",
	} {
		_, err := parseConfig([]byte(bad))
		if err == nil || !strings.Contains(err.Error(), place) {
			t.Errorf("%s: %v", bad, err)
		} else if strings.Contains(strings.ToLower(err.Error()), testKey[1:]) {
			t.Errorf("the key is in the message: %v", err)
		}
	}
}

func allowing(x string) string {
	return `{"v":1,"limit":131072,"sites":{"toko":{"profile":"common","allow":[` + x + `]}}}`
}

// Everything that does not fit exactly is refused as a whole, and the status names the place.
func TestSettingsThatDoNotFitAreRefused(t *testing.T) {
	many := strings.TrimSuffix(strings.Repeat(`{"rule":941100,"page":"/","field":""},`, 201), ",")
	for bad, place := range map[string]string{
		"":                                     "JSON",
		"null":                                 "v:",
		`{"v":2,"limit":131072,"sites":{}}`:    "v:",
		`{"v":1,"limit":131073,"sites":{}}`:    "limit",
		`{"v":1,"limit":0,"sites":{}}`:         "limit",
		`{"v":1,"limit":131072,"sites":{}} {}`: "JSON",
		`{"v":1,"limit":131072,"sites":{},"secRules":"SecRuleEngine Off"}`:        "JSON",
		`{"v":1,"limit":131072,"sites":{"Toko":{"profile":"common","allow":[]}}}`: "sites:",
		`{"v":1,"limit":131072,"sites":{"../x":{"profile":"common","allow":[]}}}`: "sites:",
		`{"v":1,"limit":131072,"sites":{"toko":{"profile":"drupal","allow":[]}}}`: "sites.toko.profile",
		`{"v":1,"limit":131072,"sites":{"toko":{"allow":[]}}}`:                    "sites.toko.profile",
		allowing(many): "more than 200",
		allowing(`{"rule":-1,"page":"/","field":""}`):                                      "allow[0].rule",
		allowing(`{"rule":"941100","page":"/","field":""}`):                                "JSON",
		allowing(`{"rule":949110,"page":"/","field":""}`):                                  "allow[0].rule",
		allowing(`{"rule":901200,"page":"/","field":""}`):                                  "allow[0].rule",
		allowing(`{"rule":90010,"page":"/","field":""}`):                                   "allow[0].rule",
		allowing(`{"rule":941100,"page":"/","field":""},{"rule":1,"page":"/","field":""}`): "allow[1].rule",
		allowing(`{"rule":941100,"page":"","field":""}`):                                   "allow[0].page",
		allowing(`{"rule":941100,"page":"x","field":""}`):                                  "allow[0].page",
		allowing(`{"rule":941100,"page":"*","field":""}`):                                  "allow[0].page",
		allowing(`{"rule":941100,"page":"/a*b","field":""}`):                               "allow[0].page",
		allowing(`{"rule":941100,"page":"/a?b=1","field":""}`):                             "allow[0].page",
		allowing(`{"rule":941100,"page":"/a\nSecRuleEngine Off","field":""}`):              "allow[0].page",
		allowing(`{"rule":941100,"page":"/` + strings.Repeat("a", 200) + `","field":""}`):  "allow[0].page",
		allowing(`{"rule":941100,"page":"/","field":"a b"}`):                               "allow[0].field",
		allowing(`{"rule":941100,"page":"/","field":"a;ARGS"}`):                            "allow[0].field",
		allowing(`{"rule":941100,"page":"/","field":"` + strings.Repeat("a", 61) + `"}`):   "allow[0].field",
		allowing(`{"rule":0,"page":"/","field":"isi"}`):                                    "allow[0].field",
	} {
		if _, err := parseConfig([]byte(bad)); err == nil || !strings.Contains(err.Error(), place) {
			t.Errorf("%.120s: %v", bad, err)
		}
	}
}

func TestAStarInAFieldIsANumber(t *testing.T) {
	for name, want := range map[string]bool{
		"isi": true, "json.baris.*.catatan": true, "baris[*][isi]": true, "a.*.*.b": true, "a[*][*]": true, "*": true,
		"is*": false, "*isi": false, "json.*x.a": false, "a.**.b": false, "a b": false, "a.*.b c": false,
	} {
		x := exception{Rule: 941100, Page: "/x", Field: name}
		if got := x.wrong() == ""; got != want {
			t.Errorf("%s: %v", name, got)
		}
	}
}

func TestAPageIsExactOrABeginning(t *testing.T) {
	s := site{Allow: []exception{{Rule: 941100, Page: "/tulisan/simpan"}, {Rule: 942100, Page: "/hook/*"}, {Rule: 0, Page: "/hook/github"}}}
	for target, want := range map[string]string{
		"/tulisan/simpan":           "[941100] true",
		"/tulisan/simpan?a=1":       "[941100] true",
		"/tulisan//./simpan":        "[941100] true",
		"/tulisan/%73impan":         "[941100] true",
		"/x/../tulisan/simpan":      "[941100] true",
		"/tulisan/simpan/":          "[] true",
		"/tulisan/simpanan":         "[] true",
		"/tulisan":                  "[] true",
		"/hook/github":              "[942100] false",
		"/hook/github/2":            "[942100] true",
		"/hook":                     "[] true",
		"/hook/../masuk":            "[] true",
		"/hook/%2e%2e/masuk":        "[] true",
		"/hook/github/..%2f..%2fx":  "[] true",
		"/hook/github%2f..%2fmasuk": "[942100] true",
	} {
		rules, body := s.allowed(page(request("POST", target, "", "")))
		ids := []int{}
		for _, x := range rules {
			ids = append(ids, x.Rule)
		}
		if got := fmt.Sprint(ids, body); got != want {
			t.Errorf("%s: %s, not %s", target, got, want)
		}
	}
}

func TestKeysInAnAddressAreHidden(t *testing.T) {
	for target, want := range map[string]string{
		"/":                     "/",
		"/tulisan/simpan?isi=x": "/tulisan/simpan",
		"/tulisan/simpan/":      "/tulisan/simpan/",
		"/reset-password/" + strings.Repeat("a1B2", 16) + "?email=x": "/reset-password/***",
		"/email/verify/7/" + strings.Repeat("0a", 20):                "/email/verify/7/***",
		"/unduh/" + strings.Repeat("a1B2", 5):                        "/unduh/***",
		"/magic/01234567-89ab-cdef-0123-456789abcdef":                "/magic/***",
		"/pesanan/01234567-89ab-cdef-0123-456789abcdef":              "/pesanan/01234567-89ab-cdef-0123-456789abcdef",
		"/undangan/invitation/pernikahan-budi-dan-ani":               "/undangan/invitation/pernikahan-budi-dan-ani",
		"/undangan-pernikahan-budi-dan-ani-2026":                     "/undangan-pernikahan-budi-dan-ani-2026",
		"/build/assets/app-4ed993c7.js":                              "/build/assets/app-4ed993c7.js",
		"/kabar%20baru/a%2Fb":                                        "/kabar baru/a/b",
		"/" + strings.Repeat("é/", 150):                              "/" + strings.Repeat("é/", 66),
	} {
		if got := shown(page(request("GET", target, "", ""))); got != want {
			t.Errorf("%s: %s, not %s", target, got, want)
		}
	}
}

func TestTheHeadersOfNginxAreNotTakenAsTheyAre(t *testing.T) {
	r := request("KATASANDI", "/", "", "", "X-Mp-Id", "a b", "X-Mp-Ip", "bukan alamat")
	if method(r) != "?" || requestID(r) != "" || visitor(r) != "" {
		t.Errorf("%q %q %q", method(r), requestID(r), visitor(r))
	}
	r = request("GET", "/", "", "", "X-Mp-Id", "0123456789abcdef0123456789abcdef", "X-Mp-Ip", "::ffff:203.0.113.7")
	if method(r) != "GET" || requestID(r) != "0123456789abcdef0123456789abcdef" || visitor(r) != "203.0.113.7" {
		t.Errorf("%q %q %q", method(r), requestID(r), visitor(r))
	}
}

func TestALineOfTheLogHasTheAgreedShape(t *testing.T) {
	b, _ := json.Marshal(record{T: 1798700000, Site: "toko", ID: "a1", IP: "203.0.113.7", Method: "POST", Page: "/tulisan/simpan", Verdict: would, Score: 10, Rules: []hit{{941100, "xss", []string{"isi"}, 5, true}}})
	if want := `{"t":1798700000,"h":"toko","i":"a1","ip":"203.0.113.7","m":"POST","u":"/tulisan/simpan","v":"would","n":10,"why":"","r":[{"id":941100,"k":"xss","f":["isi"],"s":5,"l":true}]}`; string(b) != want {
		t.Errorf("%s", b)
	}
}
