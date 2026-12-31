package inspect

import (
	"net/http"
	"os"
	"strings"
	"testing"
)

// A visitor also sends things without a name, and then they come out of the engine as a name. This one looks like a proper name and sets off a rule.
func TestSomethingWithoutANameIsNotTakenForOne(t *testing.T) {
	const secret = "KucingHitam-" + marker
	b := start(t, settings)
	for name, r := range map[string]*http.Request{
		"plain text":       request("POST", "/x", "text/plain", secret),
		"plain text with=": request("POST", "/x", "text/plain", secret+"=="),
		"no type":          request("POST", "/x", "", secret+"=="),
		"form":             request("POST", "/x", form, secret),
		"form, one of two": request("POST", "/x", form, "a=1&"+secret),
		"address":          request("GET", "/x?"+secret, "", ""),
		"cookie":           request("GET", "/x", "", "", "Cookie", secret),
		"empty JSON":       request("POST", "/x", jsonT, `{"`+secret+`":""}`),
		"long key":         request("GET", "/x?a1b2c3d4e5f6a7b8c9d0."+marker+"=1", "", ""),
	} {
		if b.passes(r) && name != "plain text with=" {
			t.Errorf("%s: this should set off a rule", name)
		}
	}
	for _, r := range b.lines() {
		for _, h := range r.Rules {
			if h.ID < 942000 { // about a header
				continue
			}
			if len(h.Fields) > 1 || len(h.Fields) == 1 && h.Fields[0] != "?" {
				t.Errorf("%+v", h)
			}
		}
	}
	raw, _ := os.ReadFile(options(b.dir).Log)
	if s := string(raw); strings.Contains(s, "Kucing") || strings.Contains(s, "a1b2") || strings.Contains(s, marker) || strings.Count(s, "\n") < 8 {
		t.Errorf("%s", s)
	}
}

// The texts of the engine quote what they matched. Rule 942001 does so on purpose.
func TestTheTextsOfTheEngineAreNotUsed(t *testing.T) {
	const secret = "KucingHitam77 " + marker
	b := start(t, settings)
	for _, r := range []*http.Request{
		request("POST", "/x", form, "password="+secret), request("POST", "/x", jsonT, `{"password":"`+secret+`"}`), request("POST", "/x", jsonT, `{"password":"`+secret),
		request("GET", "/x", "", "", "Authorization", "Bearer "+secret), request("GET", "/x", "", "", "Cookie", "sesi="+secret),
		request("POST", "/x", form, "password="+secret, "Content-Encoding", "br"),
	} {
		b.passes(r)
		b.send("log", request(r.Method, r.RequestURI, r.Header.Get("Content-Type"), "password="+secret))
	}
	b.lines()
	raw, _ := os.ReadFile(options(b.dir).Log)
	if s := string(raw); strings.Contains(s, "Kucing") || strings.Contains(s, marker) || strings.Count(s, "\n") < 8 || !strings.Contains(s, `"password"`) {
		t.Errorf("%s", s)
	}
}
