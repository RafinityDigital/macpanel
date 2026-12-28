package server_test

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const tgToken = "123456789" + ":" + "AAExampleExampleExampleExample_Exam"

type fakeTelegram struct {
	mu     sync.Mutex
	sent   []map[string]any
	answer map[string]string // method -> body; without one the method succeeds
	srv    *httptest.Server
}

func newFakeTelegram(t *testing.T) *fakeTelegram {
	f := &fakeTelegram{answer: map[string]string{"getMe": `{"ok":true,"result":{"username":"toko_bot"}}`}}
	f.srv = httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		tok, method, _ := strings.Cut(strings.TrimPrefix(r.URL.Path, "/bot"), "/")
		if tok != tgToken {
			_, _ = io.WriteString(w, `{"ok":false,"error_code":401,"description":"Unauthorized"}`)
			return
		}
		var m map[string]any
		_ = json.NewDecoder(r.Body).Decode(&m)
		f.mu.Lock()
		defer f.mu.Unlock()
		if ans := f.answer[method+fmt.Sprint(m["chat_id"])]; ans != "" {
			_, _ = io.WriteString(w, ans)
			return
		}
		if ans := f.answer[method]; ans != "" {
			_, _ = io.WriteString(w, ans)
			return
		}
		if method == "sendMessage" {
			f.sent = append(f.sent, m)
		}
		_, _ = io.WriteString(w, `{"ok":true,"result":{}}`)
	}))
	t.Cleanup(f.srv.Close)
	return f
}

func (f *fakeTelegram) set(k, v string) { f.mu.Lock(); f.answer[k] = v; f.mu.Unlock() }
func (f *fakeTelegram) texts() (out []string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	for _, m := range f.sent {
		out = append(out, fmt.Sprint(m["chat_id"], " ", m["text"]))
	}
	return out
}

func TestTelegramSetup(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f := newFakeTelegram(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	overview.SetTelegramBase(o.App, f.srv.URL)
	post := func(path, body string, want int) string {
		t.Helper()
		c, b := o.Post("/api/notify/telegram"+path, body)
		if c != want {
			t.Fatalf("%s %s: %d %s", path, body, c, b)
		}
		if strings.Contains(b, "AAExample") {
			t.Fatalf("the token came back: %s", b)
		}
		return b
	}
	post("", `{"token":"`+tgToken+`"}`, 403) // asks for the password again
	o.Stepup()
	post("", `{}`, 400)
	post("", `{"enabled":true}`, 400)
	post("/test", `{}`, 400)
	post("/chats", `{}`, 400)
	for _, bad := range []string{"", "abc", tgToken + "/../x", "1:" + strings.Repeat("a", 35), tgToken + "\\n"} {
		post("", `{"token":"`+bad+`"}`, 400)
	}
	post("", `{"token":"987654321`+":"+`AAExampleExampleExampleExample_Exam"}`, 400) // refused by Telegram: not stored
	if b := post("", `{"token":"`+tgToken+`"}`, 200); !strings.Contains(b, `"bot":"toko_bot"`) || !strings.Contains(b, `"enabled":false`) {
		t.Fatal(b)
	}
	f.set("getUpdates", `{"ok":true,"result":[
	  {"message":{"chat":{"id":77,"type":"private","first_name":"Ani","last_name":"B"}}},
	  {"my_chat_member":{"chat":{"id":-100123,"type":"supergroup","title":"Tim Dev"}}},
	  {"message":{"chat":{"id":77,"type":"private","first_name":"Ani","last_name":"B"}}},{"poll":{}}]}`)
	if b := post("/chats", `{}`, 200); !strings.Contains(b, `[{"id":"77","name":"Ani B","type":"private"},{"id":"-100123","name":"Tim Dev","type":"supergroup"}]`) {
		t.Fatal(b)
	}
	f.set("getUpdates", `{"ok":false,"error_code":409,"description":"Conflict"}`)
	post("/chats", `{}`, 502)
	for _, bad := range []string{"@tim", "0", "-", "12 3", strings.Repeat("9", 30)} {
		post("", `{"chat":"`+bad+`"}`, 400)
	}
	post("", `{"chat":"-100123","chat_name":"Tim Dev"}`, 200)
	if b := post("/test", `{}`, 200); !strings.Contains(b, `"ok":true`) || len(f.texts()) != 1 || !strings.HasPrefix(f.texts()[0], "-100123 ") {
		t.Fatal(b, f.texts())
	}
	// The old id of a group that became a supergroup is replaced by the new one.
	f.set("sendMessage-100123", `{"ok":false,"error_code":400,"description":"group chat was upgraded","parameters":{"migrate_to_chat_id":-100999}}`)
	post("/test", `{}`, 200)
	if got := o.App.Store.Setting("notify_tg_chat", ""); got != "-100999" || !strings.HasPrefix(f.texts()[1], "-100999 ") {
		t.Fatal(got, f.texts())
	}
	f.set("sendMessage", `{"ok":false,"error_code":403,"description":"bot was kicked `+tgToken+`"}`)
	if b := post("/test", `{}`, 200); !strings.Contains(b, `"ok":false`) || !strings.Contains(b, "tidak boleh menulis") {
		t.Fatal(b)
	}
	post("", `{"enabled":true}`, 200)
	if raw := o.App.Store.Setting("notify_tg_token_enc", ""); raw == "" || strings.Contains(raw, "AAExample") {
		t.Fatal("the token is stored readable")
	}
	if b := post("", `{"clear":true}`, 200); !strings.Contains(b, `"token_set":false`) || !strings.Contains(b, `"chat":""`) {
		t.Fatal(b)
	}
	f.srv.Close() // an error of the HTTP client holds the address, and the address holds the token
	if b := post("", `{"token":"`+tgToken+`"}`, 400); !strings.Contains(b, "tidak bisa dihubungi") {
		t.Fatal(b)
	}
	for _, scope := range []string{"full"} {
		tok, _ := o.MkToken(scope)
		if c, _ := o.Bearer("POST", "/api/notify/telegram/test", `{}`, tok); c != 403 {
			t.Errorf("an API token may not touch it: %d", c)
		}
	}
}

func TestAlertsGoToEveryChannelThatIsOn(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	tg, nt := newFakeTelegram(t), newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, tg.srv.Client(), true)
	overview.SetTelegramBase(o.App, tg.srv.URL)
	temp := 50.0
	hardware.SetFetch(o.App, func() (hardware.Snapshot, error) { return goodSnap(temp), nil }, nil)
	o.Stepup()
	ok := func(path, body string) {
		t.Helper()
		if c, b := o.Post(path, body); c != 200 {
			t.Fatal(c, b)
		}
	}
	tick := func(cpu float64) {
		temp = cpu
		o.Advance(61 * time.Second)
		hardware.Sample(o.App, o.Now())
		overview.NotifyTick(o.App, o.Now())
	}
	ok("/api/notify/telegram", `{"token":"`+tgToken+`"}`)
	ok("/api/notify/telegram", `{"chat":"77","enabled":true}`)
	tick(97)
	if len(tg.texts()) != 0 {
		t.Fatal("what already exists when it is turned on is not sent", tg.texts())
	}
	tick(50)
	tick(97)
	tick(97)
	if l := tg.texts(); len(l) != 1 || !strings.Contains(l[0], "Suhu CPU tinggi") || !strings.Contains(l[0], "97") {
		t.Fatalf("Telegram alone: %q", l)
	}
	// ntfy joins: no flood, no second message about what is known.
	ok("/api/notify", `{"server":"`+nt.srv.URL+`","topic":"`+topic+`","enabled":true}`)
	tick(97)
	if len(tg.texts()) != 1 || nt.n() != 0 {
		t.Fatal(tg.texts(), nt.n())
	}
	// One channel is down: the other one gets the message once, not again on every tick.
	nt.setCode(500)
	tick(50)
	tick(50)
	if l := tg.texts(); len(l) != 2 || !strings.HasPrefix(l[1], "77 \u2705") {
		t.Fatalf("%q", l)
	}
	nt.setCode(200)
	before := nt.n()
	tick(97)
	tick(97)
	if len(tg.texts()) != 3 || nt.n() != before+1 {
		t.Fatal("both", tg.texts(), nt.n()-before)
	}
	if _, b := o.GetJSON("/api/alerts"); !strings.Contains(b, `"both:`) {
		t.Fatal(b)
	}
}
