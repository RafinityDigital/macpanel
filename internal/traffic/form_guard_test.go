package traffic_test

import (
	"fmt"
	"slices"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

type formLog struct {
	e    *guardEnv
	rows []string // the newest first
	n    int
	rule int // which one the next request meets
}

func (f *formLog) add(ip, page, field, verdict string, at int64) {
	f.n++
	f.rows = slices.Insert(f.rows, 0, fmt.Sprintf(`{"t":%d,"h":"toko","i":"%032x","ip":%q,"m":"POST","u":%q,"v":%q,"n":5,"why":"","r":[{"id":%d,"k":"sqli","f":[%q],"s":5,"data":"RAHASIA123"}]}`, at, f.n, ip, page, verdict, 942100+f.rule, field))
}

// look is what the panel does in the next 15 seconds.
func (f *formLog) look(mode, allow string) {
	f.e.put("body-status", fmt.Sprintf(`{"running":true,"why":"","since":1,"limit":131072,"rules":"4.25.1","sites":[{"site":"toko","mode":%q,"chosen":false,"public":true,"profile":"common","allow":%s}],"counts":{"checked":%d,"blocked":0,"would":%d,"skipped":{},"dropped":0}}`, mode, allow, f.n, f.n))
	f.e.put("body-found", `{"rows":[`+strings.Join(f.rows, ",")+`],"more":false}`)
	f.e.move(15)
	traffic.BodyTick(f.e.App, f.e.Now())
	f.e.round()
}

func TestAnAttackThroughFormsIsBlockedAndTheHistoryShowsWhere(t *testing.T) {
	for verdict, mode := range map[string]string{"would": "log", "block": "block"} {
		t.Run(mode, func(t *testing.T) {
			e := newGuard(t)
			f := &formLog{e: e}
			for i := range 14 {
				f.rule = i
				f.add("203.0.113.7", fmt.Sprint("/halaman-", string(rune('a'+i))), "cari", verdict, e.Now().Unix())
			}
			for i := range 30 {
				f.rule = i % 14
				f.add("203.0.113.8", "/tulisan/simpan", "isi", verdict, e.Now().Unix())
			}
			f.look(mode, `[]`)
			f.look(mode, `[]`)
			if n := e.calls("waf auto ban"); len(n) != 0 {
				t.Fatalf("14 signs, and one form that is sent again and again: %v", n)
			}
			f.rule = 14
			f.add("203.0.113.7", "/masuk", "email", verdict, e.Now().Unix())
			f.look(mode, `[]`)
			if n := e.calls("waf auto ban"); len(n) != 1 || !strings.Contains(n[0], `"why":"form","sites":["toko"]`) || fmt.Sprint(e.bans()) != "[203.0.113.7]" {
				t.Fatalf("%v %v", n, e.bans())
			}
			list, _ := e.events(1)
			if len(list) != 1 || list[0].Why != core.SignForm || list[0].N != 15 || len(list[0].Signs) != 15 {
				t.Fatalf("%+v", list)
			}
			want := map[string]int{"would": 0, "block": 403}[verdict]
			if s := list[0].Signs[14]; s.What != "form" || s.Path != "/masuk" || s.Field != "email" || s.Kind != "sqli" || s.Status != want || s.Site != "toko" {
				t.Errorf("%+v", s)
			}
			if _, b := e.get("/api/waf/events?days=1"); strings.Contains(b, "RAHASIA") {
				t.Error("what was sent is in the history")
			}

			// Let go by the owner: the same rows are still in the record, and must not block the address again.
			if c, b := e.post("/api/waf/auto/release", `{"ip":"203.0.113.7","then":""}`); c != 200 {
				t.Fatalf("%d %s", c, b)
			}
			f.add("203.0.113.9", "/lain", "x", verdict, e.Now().Unix())
			f.look(mode, `[]`)
			if n := e.calls("waf auto ban"); len(n) != 1 || len(e.bans()) != 0 {
				t.Errorf("counted twice: %v", e.bans())
			}
		})
	}
}

// One request that is sent again and again is one sign. Hundreds of them must not push the others out of what the panel reads.
func TestAnAttackDoesNotHideBehindTheSameRequest(t *testing.T) {
	e := newGuard(t)
	f := &formLog{e: e}
	for i := range 20 {
		f.rule = i
		f.add("203.0.113.7", fmt.Sprint("/halaman-", string(rune('a'+i))), "cari", "would", e.Now().Unix())
	}
	for range 1500 {
		f.add("203.0.113.7", "/halaman-a", "cari", "would", e.Now().Unix())
	}
	f.look("log", `[]`)
	if fmt.Sprint(e.bans()) != "[203.0.113.7]" {
		t.Errorf("%v", e.bans())
	}
}

func TestFormsAreOnlyCountedWhileAutomaticBlockingIsOn(t *testing.T) {
	e := newGuard(t)
	f := &formLog{e: e}
	attack := func(n int) {
		for i := range n {
			f.rule = i
			f.add("203.0.113.7", fmt.Sprint("/halaman-", string(rune('a'+i))), "cari", "would", e.Now().Unix())
		}
	}
	e.put("nginx/guard/guard.json", `{"auto":{"on":false,"limit":10,"bans":[]}}`)
	attack(15)
	f.look("log", `[]`)
	if n := e.calls("waf body found"); len(n) != 0 {
		t.Errorf("nobody needs the list: %v", n)
	}
	e.put("nginx/guard/guard.json", `{"auto":{"on":true,"limit":10,"bans":[]}}`)
	f.look("log", `[]`)
	f.look("log", `[]`)
	if len(e.bans()) != 0 {
		t.Error("what happened while it was off counts")
	}
	attack(5)
	for i := range 4 {
		e.ask("toko", "203.0.113.7", fmt.Sprint("/.env", i))
	}
	f.look("log", `[]`)
	// Allowed by the owner in the panel, before the next look: its sign is gone at once.
	if c, b := e.post("/api/sites/toko/waf/body/allow", `{"rule":942100,"page":"/*","field":"cari"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	e.ask("toko", "203.0.113.7", "/.env")
	e.round()
	if len(e.bans()) != 0 {
		t.Error("what the owner allowed still counts")
	}
	allow := `[{"rule":942100,"page":"/*","field":"cari"}]`
	attack(1)
	f.look("log", allow)
	if len(e.bans()) != 0 {
		t.Error("what the owner allowed counts")
	}
	n := len(e.calls("waf body found"))
	for range 10 {
		f.look("log", allow)
	}
	if got := len(e.calls("waf body found")); got > n+1 {
		t.Errorf("nothing new was found, and the list was read %d times", got-n)
	}
	for i := range 15 {
		f.rule = 50 + i
		f.add("203.0.113.7", fmt.Sprint("/lain-", string(rune('a'+i))), "nama", "would", e.Now().Unix())
	}
	e.Mu.Lock() // an update can take hours, and an attacker does not wait
	f.look("log", allow)
	e.Mu.Unlock()
	if fmt.Sprint(e.bans()) != "[203.0.113.7]" {
		t.Errorf("%v", e.bans())
	}
}

func TestOrdinaryInputIsMarkedInTheList(t *testing.T) {
	e := newGuard(t)
	f := &formLog{e: e}
	one := func(ip string) {
		f.add(ip, "/tulisan/12/simpan", "isi", "would", e.Now().Unix())
		f.look("log", `[]`)
	}
	marked := func() bool {
		_, b := e.get("/api/sites/toko/waf/body")
		if !strings.Contains(b, `"page":"/tulisan/*/simpan"`) || !strings.Contains(b, `"result":"would"`) {
			t.Fatal(b)
		}
		return strings.Contains(b, `"usual":true`)
	}
	one("198.51.100.1")
	one("198.51.100.2")
	if marked() {
		t.Error("two visitors on one day")
	}
	e.move(24 * 3600)
	one("198.51.100.3")
	if !marked() {
		t.Error("three visitors on two days")
	}
}
