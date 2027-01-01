package testenv

import (
	"fmt"
	"strings"
	"testing"
	"time"
)

// The mode for a site under attack and the lists of known bad addresses, as `macpanel public attack` and `macpanel waf lists` answer about them. The shapes are
// the agreement between the panel and the CLI.

// AttackSite is one site of that answer; passed < 0 = the program did not answer.
func AttackSite(site string, on bool, since, until int64, passed int) string {
	n := "null"
	if passed >= 0 {
		n = fmt.Sprint(passed)
	}
	return fmt.Sprintf(`{"site":%q,"public":true,"on":%t,"since":%d,"until":%d,"page":%t,"free":["/api"],"asked":%s,"passed":%s}`, site, on, since, until, on, n, n)
}

func AttackStatus(down int64, sites ...string) string {
	why := ""
	if down > 0 {
		why = "stuck"
	}
	return fmt.Sprintf(`{"down":%d,"why":%q,"sites":[%s]}`, down, why, strings.Join(sites, ","))
}

const ListsStatus = `{"on":true,"sources":[
{"id":"spamhaus","used":true,"count":1859,"fetched":1799990000,"issued":1799980000,"stale":false,"dropped":false,"error":"","tried":1799990000,"credit":"(c) contoh"},
{"id":"cins","used":false,"count":0,"fetched":0,"issued":0,"stale":false,"dropped":false,"error":"","tried":0,"credit":""}],"next":1800080000}`

const fakeAttack = `D=$(dirname "$0")
case "$1 $2 $3" in
"waf status --json") echo '{"on":true,"rates":[],"sites":[],"ips":[],"blocks":[]}';;
"waf body status") cat "$D/body-status.json";;
"waf body found") echo '{"rows":[],"more":false}';;
"waf body _heal") [ -f "$D/attack-healed.json" ] && cp "$D/attack-healed.json" "$D/attack.json"; echo "OK: ok";;
"public attack status") [ -f "$D/attack-fail" ] && exit 1; cat "$D/attack.json";;
"public attack _tidy") [ -f "$D/tidy-fail" ] && { echo "macpanel: sedang dipakai perintah lain" >&2; exit 1; }; cp "$D/attack-tidied.json" "$D/attack.json"; echo "OK: dirapikan";;
"public attack on") [ -f "$D/attack-refused" ] && { echo "macpanel: situs ini belum terbuka ke internet" >&2; exit 1; }; echo "OK: menyala";;
"waf lists status") [ -f "$D/lists-fail" ] && exit 1; cat "$D/lists.json";;
"waf lists set"|"waf lists update") [ -f "$D/lists-refused" ] && { echo "macpanel: daftar tidak bisa diunduh, jadi tetap mati" >&2; exit 1; }; echo "OK: daftar";;
*) echo "OK: $3 $4";;
esac`

// NewAttackEnv: demo and api are open to the internet, nobody is under attack, and one list is in use.
func NewAttackEnv(t *testing.T) *opsEnv {
	t.Helper()
	o := NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	o.fake(fakeAttack)
	o.SetFile("attack.json", AttackStatus(0, AttackSite("demo", false, 0, 0, 0), AttackSite("api", false, 0, 0, 0)))
	o.SetFile("lists.json", ListsStatus)
	o.UnderAttack(false)
	return o
}

// UnderAttack: what `waf body status` says about the program that signs the passes. No site has its forms checked.
func (o *opsEnv) UnderAttack(used bool) {
	o.SetFile("body-status.json", fmt.Sprintf(`{"running":%t,"why":"unused","attack":%t,"sites":[]}`, used, used))
}
