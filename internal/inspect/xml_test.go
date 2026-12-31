package inspect

import (
	"regexp"
	"slices"
	"testing"
)

var isonlyRE = regexp.MustCompile(`isonly:\w+`)

func TestElementsOfHTMLInXML(t *testing.T) {
	for body, want := range map[string]string{
		`<a><param>x</param></a>`:                        `<a><paraX>x</paraX></a>`,
		`<a:link href="/x" >y</a:link >`:                 `<a:linX href="/x" >y</a:linX >`,
		"<rss><LINK\n/><br/><hr /></rss>":                "<rss><LINX\n/><bX/><hX /></rss>",
		`<a b="&lt;br>"><![CDATA[<br><link>]]><br/></a>`: `<a b="&lt;br>"><![CDATA[<br><link>]]><bX/></a>`,
		`<!-- <br> --><a>&lt;br&gt;<col/></a>`:           `<!-- <br> --><a>&lt;br&gt;<coX/></a>`,
		`<a><params/><linked/><b.link/></a>`:             `<a><params/><linked/><b.link/></a>`,
		`<a><br></a>`:                                    `<a><br></a>`,
		`<a><br/>&nbsp;</a>`:                             `<a><br/>&nbsp;</a>`,
		`<br`:                                            `<br`,
		`bukan <br/> XML <`:                              `bukan <br/> XML <`,
		`<?xml version="1.0"?><img src="a"/>`:            `<?xml version="1.0"?><imX src="a"/>`,
	} {
		in := []byte(body)
		if got := string(readable(in)); got != want {
			t.Errorf("%s: %s", body, got)
		}
		if string(in) != body {
			t.Errorf("%s: the body itself was changed", body)
		}
	}
}

// What stands between such elements is looked at, instead of the whole body being called unreadable.
func TestTheTextOfXMLRPCIsLookedAt(t *testing.T) {
	v := post(t, "plain", "/xmlrpc.php", "text/xml", `<methodCall><params><param><value>&lt;script&gt;</value></param></params></methodCall>`)
	if ids := v.ids(); slices.Contains(ids, 200002) || !slices.ContainsFunc(v.hits, func(h hit) bool { return h.Kind == "xss" }) {
		t.Errorf("%+v", v)
	}
}

func TestTheAttributesOfXMLAreLookedAt(t *testing.T) {
	if v := post(t, "plain", "/x", "text/xml", `<a><b c="`+sampleFile+`">x</b></a>`); !v.refuse() {
		t.Errorf("%+v", v)
	}
}

func TestEveryShapeInTheRulesIsKnown(t *testing.T) {
	b, err := files.ReadFile("rules/before.conf")
	if err != nil {
		t.Fatal(err)
	}
	for name, s := range shapes {
		if !slices.Contains(isonlyRE.FindAllString(string(b), -1), "isonly:"+name) || len(s.rules()) == 0 {
			t.Errorf("%s is not used", name)
		}
	}
	if n := len(isonlyRE.FindAllString(string(b), -1)); n != len(shapes) {
		t.Errorf("%d uses, %d shapes", n, len(shapes))
	}
	if n := len(attackRules()); n < 150 {
		t.Errorf("%d rules", n)
	}
}
