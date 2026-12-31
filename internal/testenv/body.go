package testenv

import "testing"

// The check of forms as `macpanel waf body` answers about it: demo only logs, api refuses. The shapes are the agreement between the panel and
// cli/labcli/waf.py.
const (
	BodyStatus = `{"running":true,"why":"","since":1799900000,"limit":131072,"rules":"4.25.1","sites":[
{"site":"demo","mode":"log","chosen":false,"public":true,"profile":"common","allow":[{"rule":941100,"page":"/admin/halaman","field":"konten"},{"rule":0,"page":"/hook/*","field":""}]},
{"site":"api","mode":"block","chosen":true,"public":true,"profile":"common","allow":[]}],
"counts":{"checked":120,"blocked":2,"would":5,"skipped":{"big":3,"fields":0,"busy":1,"encoded":0},"dropped":0}}`

	BodyFound = `{"rows":[
{"t":1799999000,"h":"demo","i":"7f3a91c0aaaaaaaaaaaaaaaaaaaaaaaa","ip":"203.0.113.7","m":"POST","u":"/tulisan/12/simpan","v":"would","n":10,"why":"","r":[{"id":941100,"k":"xss","f":["isi"],"s":5},{"id":941160,"k":"xss","f":["isi"],"s":5}]},
{"t":1799998000,"h":"demo","i":"7f3a91c1aaaaaaaaaaaaaaaaaaaaaaaa","ip":"203.0.113.8","m":"POST","u":"/tulisan/13/simpan","v":"would","n":5,"why":"","r":[{"id":941100,"k":"xss","f":["isi"],"s":5}]},
{"t":1799997000,"h":"demo","i":"7f3a91c2aaaaaaaaaaaaaaaaaaaaaaaa","ip":"203.0.113.7","m":"POST","u":"/unggah","v":"skip","n":0,"why":"big","r":[]},
{"t":1799996000,"h":"api","i":"7f3a91c3aaaaaaaaaaaaaaaaaaaaaaaa","ip":"203.0.113.9","m":"POST","u":"/masuk","v":"block","n":5,"why":"","r":[{"id":942100,"k":"sqli","f":["email"],"s":5}]}],"more":false}`
)

const fakeBody = `D=$(dirname "$0")
case "$1 $2 $3" in
"waf body status") [ -f "$D/body-fail" ] && exit 1; cat "$D/body-status.json";;
"waf body found") [ -f "$D/found-fail" ] && exit 1; cat "$D/body-found.json";;
"waf body _heal") [ -f "$D/body-healed.json" ] && { cp "$D/body-healed.json" "$D/body-status.json"; exit 0; }; echo "macpanel: pemeriksanya tidak mau menyala" >&2; exit 1;;
"waf body set") [ -f "$D/set-fail" ] && { echo "macpanel: nginx menolak pengaturannya" >&2; exit 1; }; echo "OK: $4 $5";;
*) echo "OK: $3 $4";;
esac`

// NewBodyEnv: demo and api are open to the internet and have their forms checked.
func NewBodyEnv(t *testing.T) *opsEnv {
	t.Helper()
	o := NewOpsEnv(t, "")
	o.CheckForms()
	return o
}

// CheckForms does the same in an environment that was made for something else.
func (o *opsEnv) CheckForms() {
	o.fake(fakeBody)
	o.SetFile("body-status.json", BodyStatus)
	o.SetFile("body-found.json", BodyFound)
}
