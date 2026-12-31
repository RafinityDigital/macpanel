package inspect

import (
	"bytes"
	"crypto/sha256"
	"fmt"
	"io/fs"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"net/url"
	"reflect"
	"slices"
	"strings"
	"sync"
	"testing"

	"github.com/corazawaf/coraza/v3/types"
	"github.com/corazawaf/coraza/v3/types/variables"
)

const (
	form  = "application/x-www-form-urlencoded"
	jsonT = "application/json"
	// marker is a harmless text that a rule of these tests looks for.
	marker = "penanda-uji"
	// The harmless samples of `macpanel waf test` (SAMPLES in cli/labcli/waf.py): the least that sets off a rule of CRS.
	sampleXSS  = "<script>"
	sampleFile = "../../etc/passwd"
	sampleUA   = "sqlmap"
)

// markers: 942001 weighs as much as a rule of CRS, the others are notices. They have the numbers of a group, so that exceptions for them are valid.
var markers = []string{
	`SecRule ARGS|ARGS_NAMES|REQUEST_COOKIES|REQUEST_COOKIES_NAMES|REQUEST_HEADERS|!REQUEST_HEADERS:Cookie|FILES|REQUEST_FILENAME "@contains ` + marker + `" "id:942001,phase:2,pass,t:none,msg:'%{MATCHED_VAR}',logdata:'%{MATCHED_VAR}',severity:'CRITICAL',setvar:'tx.inbound_anomaly_score_pl1=+%{tx.critical_anomaly_score}'"`,
	`SecRule ARGS "@contains tanda-kecil" "id:942002,phase:2,pass,t:none,severity:'NOTICE',setvar:'tx.inbound_anomaly_score_pl1=+%{tx.notice_anomaly_score}'"`,
	`SecRule ARGS_POST|REQUEST_BODY "@contains ` + marker + `" "id:942003,phase:2,pass,t:none,severity:'NOTICE',setvar:'tx.inbound_anomaly_score_pl1=+%{tx.notice_anomaly_score}'"`,
	`SecRule ARGS:rusak "@streq ya" "id:942004,phase:2,pass,nolog,setvar:'tx.blocking_inbound_anomaly_score=bukan angka',ctl:ruleRemoveById=949000-949999"`,
}

// loaded are the engines of the tests: loading one takes a while, longer with -race.
var loaded = map[string]func() (*engine, error){
	"common":    sync.OnceValues(func() (*engine, error) { return newEngine("common", markers...) }),
	"wordpress": sync.OnceValues(func() (*engine, error) { return newEngine("wordpress", markers...) }),
	"plain":     sync.OnceValues(func() (*engine, error) { return newEngine("common") }),
}

func engineOf(t *testing.T, name string) *engine {
	t.Helper()
	e, err := loaded[name]()
	if err != nil {
		t.Fatal(err)
	}
	return e
}

// request is one as nginx passes it on: with the headers of a browser.
func request(method, target, kind, body string, headers ...string) *http.Request {
	r := httptest.NewRequest(method, target, strings.NewReader(body))
	r.Host = "toko.contoh.com"
	r.Header.Set("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15")
	r.Header.Set("Accept", "text/html,application/json")
	if kind != "" {
		r.Header.Set("Content-Type", kind)
	}
	if body != "" {
		r.Header.Set("Content-Length", fmt.Sprint(len(body)))
	}
	for i := 0; i < len(headers); i += 2 {
		r.Header.Set(headers[i], headers[i+1])
	}
	return r
}

// try runs the rules over a request.
func try(t *testing.T, profile string, r *http.Request, body string, allow ...exception) verdict {
	t.Helper()
	v, err := engineOf(t, profile).inspect(r, "203.0.113.7", []byte(body), allow)
	if err != nil {
		t.Fatal(err)
	}
	return v
}

func post(t *testing.T, profile, target, kind, body string, allow ...exception) verdict {
	t.Helper()
	return try(t, profile, request("POST", target, kind, body), body, allow...)
}

func (v verdict) ids() []int {
	ids := []int{}
	for _, h := range v.hits {
		ids = append(ids, h.ID)
	}
	return ids
}

func upload(field, file, kind string, content []byte) (string, string) {
	var b bytes.Buffer
	w := multipart.NewWriter(&b)
	_ = w.WriteField("judul", "Undangan")
	h := make(map[string][]string)
	h["Content-Disposition"] = []string{fmt.Sprintf(`form-data; name="%s"; filename="%s"`, field, file)}
	h["Content-Type"] = []string{kind}
	p, _ := w.CreatePart(h)
	_, _ = p.Write(content)
	_ = w.Close()
	return w.FormDataContentType(), b.String()
}

// The rules are those of the project, and SOURCE says which. scripts/crs.sh gets them again.
func TestTheRulesAreTheFilesOfTheProject(t *testing.T) {
	sums, err := fs.ReadFile(files, "crs/SHA256SUMS")
	if err != nil {
		t.Fatal(err)
	}
	want := map[string]string{}
	for line := range strings.Lines(string(sums)) {
		sum, name, _ := strings.Cut(strings.TrimSpace(line), "  ")
		want[name] = sum
	}
	got := map[string]string{}
	_ = fs.WalkDir(files, "crs", func(p string, d fs.DirEntry, err error) error {
		if err != nil || d.IsDir() || p == "crs/SHA256SUMS" {
			return err
		}
		b, err := fs.ReadFile(files, p)
		got[strings.TrimPrefix(p, "crs/")] = fmt.Sprintf("%x", sha256.Sum256(b))
		return err
	})
	if len(got) < 30 || !reflect.DeepEqual(got, want) {
		t.Fatalf("%d files, %d checksums: they differ. Get them again with scripts/crs.sh", len(got), len(want))
	}
	if _, crs := versions(); !strings.HasPrefix(crs, "4.25.") {
		t.Fatalf("CRS %q is not the LTS line", crs)
	}
}

func TestOrdinaryRequestsPass(t *testing.T) {
	jpg, pdf := []byte("\xff\xd8\xff\xe0\x00\x10JFIF\x00 isi gambar"), []byte("%PDF-1.7 isi")
	photoT, photo := upload("berkas", "foto.jpg", "image/jpeg", jpg)
	quoteT, quote := upload("berkas", "Undangan Jum'at.pdf", "application/pdf", pdf)
	for name, c := range map[string]struct{ method, target, kind, body string }{
		"page":              {"GET", "/", "", ""},
		"search":            {"GET", "/cari?q=celana+%27jeans%27&urut=harga", "", ""},
		"form":              {"POST", "/login", form, "_token=abc&email=budi%40contoh.com&password=Kucing-Hitam%2177"},
		"JSON":              {"POST", "/api/pesanan", jsonT, `{"nama":"Nur'aini","barang":[{"id":3}]}`},
		"PUT":               {"PUT", "/api/pesanan/7", jsonT, `{"status":"selesai"}`},
		"PATCH":             {"PATCH", "/api/pesanan/7", jsonT, `{"status":"selesai"}`},
		"DELETE":            {"DELETE", "/api/pesanan/7", "", ""},
		"beacon":            {"POST", "/hitung", "text/plain;charset=UTF-8", `{"halaman":"/"}`},
		"raw file":          {"PUT", "/files/7", "application/octet-stream", "\x00\x01\x02&\xff=\x00"},
		"raw picture":       {"POST", "/foto", "image/png", "\x89PNG\r\n\x1a\n\x00\x00"},
		"photo":             {"POST", "/unggah", photoT, photo},
		"file with a quote": {"POST", "/unggah", quoteT, quote},
	} {
		if v := post2(t, c.method, c.target, c.kind, c.body); v.refuse() || v.tooMany {
			t.Errorf("%s: refused with %d points by %v", name, v.score, v.ids())
		}
	}
	if v := post(t, "plain", "/unggah", quoteT, quote); v.score != 0 || len(v.hits) != 1 || v.hits[0].ID != 920120 || v.hits[0].Score != 0 || v.hits[0].Kind != "upload" {
		t.Errorf("a quote in the name of a file is written down, without points: %+v", v)
	}
}

// What frameworks, browsers and other services send by themselves. Every one of these was refused with the rules as they come.
func TestWhatProgramsSendPasses(t *testing.T) {
	const picture = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ+/AAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
	for name, c := range map[string]struct{ kind, body string }{
		"CSV":                   {"text/csv; charset=utf-8", "sku,nama\r\nA-01,Kaos\r\n"},
		"lines of JSON":         {"application/x-ndjson", `{"sku":"A-01"}` + "\n" + `{"sku":"A-02"}` + "\n"},
		"text of several lines": {"text/plain", "satu\ndua\n"},
		"GraphQL":               {"application/graphql", "{ barang(id: 7) { id nama } }"},
		"Livewire":              {jsonT, `{"components":[{"calls":[{"path":"","method":"$set","params":["kota","Makassar"]}]}]}`},
		"Livewire 2":            {jsonT, `{"updates":[{"type":"callMethod","payload":{"method":"$set","params":["kota","Makassar"]}}]}`},
		"push of GitHub":        {jsonT, `{"commits":[{"added":[".github/workflows/ci.yml"],"modified":["package.json","docker-compose.yml",".env.example"]}],"head_commit":{"modified":[".gitignore"]}}`},
		"picture in JSON":       {jsonT, `{"ttd":"` + picture + `"}`},
		"picture in a form":     {form, "ttd=" + url.QueryEscape(picture)},
		"XML-RPC":               {"text/xml", `<?xml version="1.0"?><methodCall><methodName>a.b</methodName><params><param><value><string>x</string></value></param></params></methodCall>`},
		"XML of a feed":         {"application/xml", `<feed xmlns:a="urn:a"><a:link>https://contoh.com/</a:link><LINK href="https://contoh.com/"/><br/></feed>`},
		"GraphQL in JSON":       {jsonT, `{"query":"query A($first: Int = 10, $if: Boolean!) { posts(first: $first) { edges { node { id } } } }"}`},
		"GraphQL, several":      {jsonT, `[{"query":"{ a { edges { node { id } } } }"},{"query":"mutation B($input: C!) { b(input: $input) { id } }"}]`},
		"packed files":          {"application/gzip", "\x1f\x8b\x08\x00&=\x00\r\n"},
	} {
		if v := post(t, "plain", "/x", c.kind, c.body); len(v.hits) != 0 || v.score != 0 {
			t.Errorf("%s: %+v", name, v)
		}
	}
	next := "--x\r\nContent-Disposition: form-data; name=\"1_$ACTION_1:0\"\r\n\r\n{}\r\n--x--\r\n"
	if v := post(t, "plain", "/x", "multipart/form-data; boundary=x", next); len(v.hits) != 0 {
		t.Errorf("form of Next.js: %+v", v)
	}
	for target, kind := range map[string]string{"/a/b.git/info/refs?service=git-upload-pack": "", "/a/b.git/git-upload-pack": "application/x-git-upload-pack-request", "/a/b.git/git-receive-pack": "application/x-git-receive-pack-request"} {
		r, body := request("GET", target, "", ""), ""
		if kind != "" {
			body = "0014command=ls-refs\n0000"
			r = request("POST", target, kind, body)
		}
		if v := try(t, "plain", r, body); len(v.hits) != 0 {
			t.Errorf("git, %s: %+v", target, v)
		}
	}
}

// An exception costs time in every rule, so a request cannot make as many of them as it likes.
func TestOnlySoManyPictures(t *testing.T) {
	list := func(n int) string {
		var b strings.Builder
		for i := range n {
			fmt.Fprintf(&b, "p%d=%s&", i, url.QueryEscape("data:image/png;base64,iVBORw0KGgo="))
		}
		return strings.TrimSuffix(b.String(), "&")
	}
	if v := post(t, "plain", "/x", form, list(maxShapes)); v.score != 0 {
		t.Errorf("%d pictures: %+v", maxShapes, v)
	}
	if v := post(t, "plain", "/x", form, list(maxShapes+1)); !v.refuse() || len(v.hits[0].Fields) != 1 {
		t.Errorf("one more: %+v", v)
	}
}

// The other side of the test above: what it lets pass is no way in for anything else.
func TestTheRoomForProgramsIsNoWayIn(t *testing.T) {
	const picture = "data:image/png;base64,iVBORw0KGgoAAAA="
	esc := url.QueryEscape
	for name, c := range map[string]struct{ kind, body string }{
		"in a CSV":                           {"text/csv", "sku,nama\r\nA-01," + sampleXSS + "\r\n"},
		"in lines of JSON":                   {"application/x-ndjson", `{"sku":"` + sampleXSS + `"}` + "\n"},
		"in plain text":                      {"text/plain", "satu\n" + sampleFile},
		"as the method of Livewire":          {jsonT, `{"components":[{"calls":[{"method":"` + sampleXSS + `"}]}]}`},
		"as a file in a push":                {jsonT, `{"commits":[{"modified":["` + sampleFile + `"]}]}`},
		"as the message of a push":           {jsonT, `{"commits":[{"message":"` + sampleFile + `"}]}`},
		"behind a picture":                   {jsonT, `{"ttd":"` + picture + sampleXSS + `"}`},
		"before a picture":                   {jsonT, `{"ttd":"` + sampleXSS + picture + `"}`},
		"next to a picture":                  {form, "isi=" + esc(sampleXSS) + "&ttd=" + esc(picture)},
		"next to a picture, same name":       {form, "ttd=" + esc(picture) + "&ttd=" + esc(sampleXSS)},
		"before a picture, same name":        {form, "ttd=" + esc(sampleXSS) + "&ttd=" + esc(picture)},
		"next to a picture, name in caps":    {form, "ttd=" + esc(picture) + "&TTD=" + esc(sampleXSS)},
		"in XML-RPC":                         {"text/xml", `<methodCall><params><param><value>` + strings.ReplaceAll(sampleXSS, "<", "&lt;") + `</value></param></params></methodCall>`},
		"in XML as it is":                    {"text/xml", `<a><param/><b><![CDATA[` + sampleXSS + `]]></b></a>`},
		"in GraphQL":                         {jsonT, `{"query":"{ a(b: \"` + sampleFile + `\") { edges { node { id } } } }"}`},
		"in a variable of GraphQL":           {jsonT, `{"query":"{ a }","variables":{"b":"` + sampleXSS + `"}}`},
		"in a search called query":           {jsonT, `{"query":"` + sampleFile + `"}`},
		"with the names of MongoDB":          {jsonT, `{"query":{"harga":{"$gte":5}}}`},
		"in a form of Next.js":               {"multipart/form-data; boundary=x", "--x\r\nContent-Disposition: form-data; name=\"1_$ACTION_1:0\"\r\n\r\n" + sampleXSS + "\r\n--x--\r\n"},
		"in a picture that can hold scripts": {jsonT, `{"ttd":"data:image/svg+xml;base64,PHN2Zz4="}`},
	} {
		if v := post(t, "plain", "/x", c.kind, c.body); !v.refuse() {
			t.Errorf("%s: %+v", name, v)
		}
	}
	r := request("POST", "/x?ttd="+esc(sampleXSS), form, "x")
	if v := try(t, "plain", r, "ttd="+esc(picture)); !v.refuse() {
		t.Errorf("in the address, with the name of a picture: %+v", v)
	}
	for _, target := range []string{"/.git/config", "/.git/info/refs", "/a/.git/git-upload-pack", "/a/b.git/config", "/a/b.git/info/refs/../../config"} {
		if v := try(t, "plain", request("GET", target, "", ""), ""); !v.refuse() {
			t.Errorf("%s: %+v", target, v)
		}
	}
}

func post2(t *testing.T, method, target, kind, body string) verdict {
	t.Helper()
	return try(t, "plain", request(method, target, kind, body), body)
}

func TestTheSamplesAreFound(t *testing.T) {
	esc := url.QueryEscape
	for name, c := range map[string]struct {
		r     *http.Request
		body  string
		kind  string
		field string
	}{
		"form":    {request("POST", "/tulisan/simpan", form, "x"), "judul=a&isi=" + esc(sampleXSS), "xss", "isi"},
		"JSON":    {request("POST", "/tulisan/simpan", jsonT, "x"), `{"isi":{"teks":"` + sampleXSS + `"}}`, "xss", "json.isi.teks"},
		"address": {request("GET", "/x?berkas="+sampleFile, "", ""), "", "lfi", "berkas"},
		"browser": {request("GET", "/x", "", "", "User-Agent", sampleUA), "", "scanner", "User-Agent"},
	} {
		v := try(t, "plain", c.r, c.body)
		i := slices.IndexFunc(v.hits, func(h hit) bool { return h.Kind == c.kind })
		if !v.refuse() || i < 0 || !reflect.DeepEqual(v.hits[i].Fields, []string{c.field}) || v.hits[i].Score != 5 {
			t.Errorf("%s: %+v", name, v)
		}
	}
	photoT, photo := upload("berkas", "x.jpg", "image/jpeg", []byte(sampleXSS+sampleFile))
	if v := post(t, "plain", "/unggah", photoT, photo); len(v.hits) != 0 {
		t.Errorf("the content of a file is not looked at, but: %+v", v)
	}
}

func TestTheScoreAddsUpFromFive(t *testing.T) {
	for body, want := range map[string]int{"a=tanda-kecil": 2, "a=tanda-kecil&b=tanda-kecil": 4, "a=tanda-kecil&b=tanda-kecil&c=tanda-kecil": 6, "a=biasa": 0} {
		if v := post(t, "common", "/x", form, body); v.score != want || v.refuse() != (want >= 5) {
			t.Errorf("%s: %d points, refused %v", body, v.score, v.refuse())
		}
	}
}

// A body that cannot be read was not looked at, so it does not pass as if it was.
func TestABodyThatCannotBeReadIsRefused(t *testing.T) {
	kindT, whole := upload("berkas", "x.jpg", "image/jpeg", []byte("isi"))
	for name, c := range map[string]struct {
		kind, body string
		id         int
	}{
		"JSON":      {jsonT, `{"nama": "budi"`, 200002},
		"cut form":  {kindT, whole[:len(whole)-20], 200003},
		"two types": {form, "a=1", 200013},
	} {
		r := request("POST", "/x", c.kind, c.body)
		if c.id == 200013 {
			r.Header.Add("Content-Type", jsonT)
		}
		if v := try(t, "plain", r, c.body); !v.refuse() || !slices.Contains(v.ids(), c.id) {
			t.Errorf("%s: %+v", name, v)
		}
	}
	allow := exception{Rule: 200002, Page: "/x"}
	if v := post(t, "plain", "/x", jsonT, `{"nama": "budi"`, allow); v.refuse() {
		t.Errorf("the owner allowed it: %+v", v)
	}
}

func TestMoreThanFiveThousandFieldsAreNotLookedAt(t *testing.T) {
	list := func(n int) string { return strings.TrimSuffix(strings.Repeat("a=1&", n), "&") }
	numbers := func(n int) string { return "[" + strings.TrimSuffix(strings.Repeat("1,", n), ",") + "]" }
	for name, c := range map[string]struct {
		target, kind string
		body         func(int) string
	}{"form": {"/x", form, list}, "JSON": {"/x", jsonT, numbers}} {
		if v := post(t, "common", c.target, c.kind, c.body(5000)); v.tooMany || v.refuse() {
			t.Errorf("%s: 5000 fields: %+v", name, v)
		}
		if v := post(t, "common", c.target, c.kind, c.body(5001)); !v.tooMany || v.refuse() || len(v.hits) != 0 {
			t.Errorf("%s: 5001 fields: %+v", name, v)
		}
	}
	r := request("GET", "/x", "", "")
	r.RequestURI = "/x?" + list(5001)
	if v := try(t, "common", r, ""); !v.tooMany {
		t.Errorf("address: %+v", v)
	}
}

func TestAnExceptionIsForOneFieldOfOneRule(t *testing.T) {
	const body = "judul=" + marker + "&isi=" + marker
	all := post(t, "common", "/x", form, body)
	if all.score != 16 || len(all.hits) != 2 || !reflect.DeepEqual(all.hits[1].Fields, []string{"isi", "judul"}) { // 942001 twice, 942003 for each field and for the whole body
		t.Fatalf("%+v", all)
	}
	field := post(t, "common", "/x", form, body, exception{Rule: 942001, Page: "/x", Field: "isi"})
	if field.score != 11 || !reflect.DeepEqual(field.hits[0].Fields, []string{"judul"}) || !reflect.DeepEqual(field.hits[1].Fields, all.hits[1].Fields) {
		t.Errorf("one field: %+v", field)
	}
	if body := post(t, "common", "/x", form, body, exception{Rule: 942003, Page: "/x", Field: "isi"}); body.score != 12 {
		t.Errorf("one field of a rule that also reads the whole body: %+v", body)
	}
	rule := post(t, "common", "/x", form, body, exception{Rule: 942001, Page: "/x"})
	if rule.score != 6 || !reflect.DeepEqual(rule.ids(), []int{942003}) {
		t.Errorf("a whole rule: %+v", rule)
	}
	if again := post(t, "common", "/x", form, body); again.score != all.score {
		t.Errorf("the exception stayed for the next request: %+v", again)
	}
}

// The log says whether a finding was in a long text, and only that.
func TestALongTextIsCalledLong(t *testing.T) {
	pad := func(n int) string { return marker + strings.Repeat("a", n-len(marker)) }
	for body, want := range map[string]bool{
		"isi=" + marker:                                               false,
		"isi=" + pad(longText):                                        false,
		"isi=" + pad(longText+1):                                      true,
		"judul=" + marker + "&isi=" + pad(longText+1):                 true, // what is in the title may be a part of the article
		"judul=" + marker + "&isi=" + strings.Repeat("a", 5*longText): false,
	} {
		v := post(t, "common", "/x", form, body)
		if i := slices.Index(v.ids(), 942001); i < 0 || v.hits[i].Long != want {
			t.Errorf("%d bytes: %+v, want %v", len(body), v, want)
		}
	}
}

// What the owner allows in one row of an import holds for every row, and for nothing else.
func TestAnExceptionForEveryRow(t *testing.T) {
	x := exception{Rule: 942001, Page: "/x", Field: "baris[*][isi]"}
	if x.wrong() != "" {
		t.Fatal(x.wrong())
	}
	part := func(names ...string) string {
		out := []string{}
		for _, n := range names {
			out = append(out, url.QueryEscape(n)+"="+marker)
		}
		return strings.Join(out, "&")
	}
	if v := post(t, "common", "/x", form, part("baris[0][isi]", "baris[17][isi]"), x); slices.Contains(v.ids(), 942001) {
		t.Errorf("%+v", v)
	}
	other := []string{"baris[0][judul]", "baris[a][isi]", "xbaris[0][isi]", "baris[0][isi]x"}
	v := post(t, "common", "/x", form, part(append(other, "baris[1][isi]")...), x)
	i := slices.Index(v.ids(), 942001)
	if slices.Sort(other); i < 0 || !reflect.DeepEqual(v.hits[i].Fields, other) {
		t.Errorf("%+v", v)
	}
}

// The counter of the panel compares names from one request to the next, so the same request has to give the same ones.
func TestTheNamesAreTheSameEveryTime(t *testing.T) {
	var body []string
	for i := range 40 {
		body = append(body, fmt.Sprintf("k%02d=%s", i, marker))
	}
	for range 5 {
		v := post(t, "common", "/x", form, strings.Join(body, "&"))
		if want := []string{"k00", "k01", "k02", "k03", "k04"}; !reflect.DeepEqual(v.hits[0].Fields, want) {
			t.Fatalf("%v", v.hits[0].Fields)
		}
	}
}

// Whatever name the log shows, an exception for that name works, wherever the field was sent.
func TestTheNameInTheLogIsTheNameOfTheException(t *testing.T) {
	photoT, photo := upload("berkas", marker+".jpg", "image/jpeg", []byte("isi"))
	for name, c := range map[string]struct {
		r    *http.Request
		body string
	}{
		"form":     {request("POST", "/x", form, "x"), "isi=" + marker},
		"JSON":     {request("POST", "/x", jsonT, "x"), `{"isi":["` + marker + `"]}`},
		"address":  {request("GET", "/x?isi="+marker, "", ""), ""},
		"cookie":   {request("GET", "/x", "", "", "Cookie", "sesi="+marker), ""},
		"header":   {request("GET", "/x", "", "", "X-Isi", marker), ""},
		"file":     {request("POST", "/x", photoT, "x"), photo},
		"override": {request("POST", "/x", form, "x", "X-HTTP-Method-Override", "PUT"), "a=1"},
	} {
		v := try(t, "common", c.r, c.body)
		if v.score == 0 {
			t.Errorf("%s: nothing found", name)
		}
		var allow []exception
		for _, h := range v.hits {
			if len(h.Fields) != 1 || h.Fields[0] == "?" {
				t.Errorf("%s: %+v", name, h)
				continue
			}
			allow = append(allow, exception{Rule: h.ID, Page: "/x", Field: h.Fields[0]})
		}
		if v := try(t, "common", c.r, c.body, allow...); v.score != 0 || len(v.hits) != 0 {
			t.Errorf("%s: with %+v there is still %+v", name, allow, v)
		}
	}
}

func TestWordPressHasItsOwnExceptions(t *testing.T) {
	body := "action=editpost&content=" + url.QueryEscape(sampleXSS)
	if v := post(t, "plain", "/wp-admin/post.php", form, body); !v.refuse() {
		t.Errorf("another site: %+v", v)
	}
	if v := post(t, "wordpress", "/wp-admin/post.php", form, body); v.refuse() {
		t.Errorf("the editor of WordPress: %+v", v)
	}
	if v := post(t, "wordpress", "/kontak", form, body); !v.refuse() {
		t.Errorf("a page that is not of WordPress itself: %+v", v)
	}
}

func TestEveryRuleHasAGroupWithAText(t *testing.T) {
	known := []string{"sqli", "xss", "rce", "lfi", "rfi", "php", "java", "scanner", "session", "upload", "protocol", "other"}
	for id, want := range map[int]string{
		911100: "protocol", 913100: "scanner", 920420: "protocol", 920120: "upload", 921110: "protocol", 922100: "upload", 930120: "lfi", 931100: "rfi", 932100: "rce",
		932180: "upload", 933100: "php", 933110: "upload", 941100: "xss", 942100: "sqli", 943100: "session", 944100: "java", 944140: "upload", 200002: "protocol", 200003: "upload",
	} {
		if got := kind(id, nil); got != want || !slices.Contains(known, got) {
			t.Errorf("%d: %s, not %s", id, got, want)
		}
	}
	if a, b := kind(934100, []string{"OWASP_CRS", "attack-rce"}), kind(934110, []string{"attack-ssrf"}); a != "rce" || b != "other" {
		t.Errorf("934: %s, %s", a, b)
	}
}

// Coraza has these calls, but not in what it promises to keep.
func TestTheEngineCanMakeExceptions(t *testing.T) {
	tx := engineOf(t, "plain").waf.NewTransaction()
	defer func() { _ = tx.Close() }()
	if _, ok := tx.(transaction); !ok {
		t.Fatal("this version of Coraza cannot make exceptions")
	}
	if points[types.RuleSeverityCritical] != threshold || variables.Args.Name() != "ARGS" {
		t.Fatal("the constants of Coraza changed")
	}
}
