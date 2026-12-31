package inspect

import (
	"bytes"
	"encoding/xml"
	"io"
	"regexp"
	"slices"
)

// voidRE finds the elements that never have an end in HTML. Coraza closes them in XML too. So <param> in every call of XML-RPC, and <link> in every feed, make the body
// unreadable for it, and then no rule sees what is in there.
var voidRE = regexp.MustCompile(`(?i)<(?:[\w.-]+:)?(?:basefont|br|area|link|img|param|hr|input|col|frame|isindex|base|meta)[\s/>]`)

// readable gives these elements a name that means nothing in HTML: <paraX>. The rules look at the texts and the attributes, never at the names of elements, and those stay as
// they are, also what looks like an element inside a text. A body that is no proper XML is left alone.
func readable(body []byte) []byte {
	if !voidRE.Match(body) {
		return body
	}
	out := slices.Clone(body)
	d := xml.NewDecoder(bytes.NewReader(body))
	for {
		start := d.InputOffset()
		t, err := d.Token()
		if err == io.EOF {
			return out
		}
		if err != nil {
			return body
		}
		switch t.(type) {
		case xml.StartElement, xml.EndElement:
		default:
			continue
		}
		tag := body[start:d.InputOffset()] // empty for the end that <a/> stands for
		if !voidRE.Match(append([]byte("<"), bytes.TrimLeft(tag, "</")...)) {
			continue
		}
		name := bytes.IndexAny(tag, " \t\r\n/>")
		if tag[1] == '/' {
			name = 2 + bytes.IndexAny(tag[2:], " \t\r\n/>")
		}
		out[int(start)+name-1] = 'X'
	}
}
