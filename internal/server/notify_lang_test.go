package server_test

import (
	"net/http"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Pesan ke ponsel dikirim dalam bahasa yang dipilih di kartu Notifikasi ponsel, dan kalimatnya sama dengan yang tampil di panel.
func TestNotifyMessagesFollowTheChosenLanguage(t *testing.T) {
	n, tick, post, get, _ := setupNotify(t, "bad")
	if get()["lang"] != "id" {
		t.Fatalf("pemasangan yang belum memilih bahasa tetap Indonesia: %v", get()["lang"])
	}
	tick(50)
	if c, b := post("/api/notify", `{"lang":"en"}`); c != 200 || !strings.Contains(b, `"lang":"en"`) {
		t.Fatalf("%d %s", c, b)
	}
	tick(97)
	tick(97)
	if m := n.f.last(); n.f.n() != 1 || m.Title != "MacPanel: CPU temperature high" || m.Body != "97 °C" {
		t.Fatalf("peringatan: %d %+v", n.f.n(), m)
	}
	tick(50)
	if m := n.f.last(); n.f.n() != 2 || m.Title != "MacPanel recovered: CPU temperature high" || m.Body != "This alert is no longer active." {
		t.Fatalf("pulih: %d %+v", n.f.n(), m)
	}
	if c, b := post("/api/notify/test", `{}`); c != 200 || n.f.last().Title != "MacPanel: test notification" || strings.Contains(n.f.last().Body, "ponsel") {
		t.Fatalf("uji: %d %s %+v", c, b, n.f.last())
	}
}

// Bahasa diganti di antara peringatan dan pulihnya: pesan pulih tidak boleh campuran dua bahasa.
func TestNotifyRecoveryUsesTheLanguageInForceNow(t *testing.T) {
	n, tick, post, _, _ := setupNotify(t, "bad")
	tick(50)
	tick(97)
	tick(97)
	if m := n.f.last(); m.Title != "MacPanel: Suhu CPU tinggi" {
		t.Fatalf("prasyarat: %+v", m)
	}
	post("/api/notify", `{"lang":"en"}`)
	tick(50)
	if m := n.f.last(); m.Title != "MacPanel recovered: CPU temperature high" {
		t.Fatalf("%+v", m)
	}
}

func TestNotifyLanguageIsValidatedAndAudited(t *testing.T) {
	_, _, post, get, env := setupNotify(t, "bad")
	for _, bad := range []string{`{"lang":""}`, `{"lang":"xx"}`, `{"lang":"EN"}`, `{"lang":"../en"}`} {
		if c, b := post("/api/notify", bad); c != 400 || !strings.Contains(b, "err.auth.invalid_language_code") {
			t.Errorf("%s: %d %s", bad, c, b)
		}
	}
	if c, _ := post("/api/notify", `{"lang":"en"}`); c != 200 || get()["lang"] != "en" {
		t.Fatalf("%d %v", c, get()["lang"])
	}
	if _, a := env.(interface{ GetJSON(string) (int, string) }).GetJSON("/api/audit?q=notify_config"); !strings.Contains(a, "bahasa=en") {
		t.Fatalf("audit: %s", a)
	}
}

// Belum ada topik dan belum ada pilihan: server menyebutnya kosong, supaya kartu menawarkan bahasa yang sedang dipakai.
func TestNotifyLanguageIsOpenUntilFirstSetup(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	lang := func() string {
		_, b := o.GetJSON("/api/notify")
		return b
	}
	if b := lang(); !strings.Contains(b, `"lang":""`) {
		t.Fatalf("belum diatur: %s", b)
	}
	o.Stepup()
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	if c, b := o.Post("/api/notify", `{"server":"`+f.srv.URL+`","topic":"`+topic+`"}`); c != http.StatusOK || !strings.Contains(b, `"lang":"id"`) {
		t.Fatalf("topik tanpa pilihan bahasa = Indonesia seperti sebelumnya: %d %s", c, b)
	}
}

func TestAutoUpdateSummaryFollowsTheChosenLanguage(t *testing.T) {
	n, _, post, _, env := setupNotify(t, "bad")
	post("/api/notify", `{"lang":"en"}`)
	app := testenv.AppOf(env)
	now := app.Now()
	send := func(id int, rest string) ntfyMsg {
		writeAuto(t, app.Home, `{"last":{"id":`+strconv.Itoa(id)+`,"at":5,"ended":`+strconv.FormatInt(now.Unix(), 10)+`,"push":true,`+rest+`}}`)
		overview.AutoUpdateTick(app, now.Add(time.Duration(id)*time.Minute))
		return n.f.last()
	}
	one := `{"name":"gh","from":"1.0","to":"1.1"}`
	if m := send(1, `"result":"ok","installed":[`+one+`],"skipped":[{"name":"php","from":"1","to":"2","reason":"runtime"}]`); m.Title != "MacPanel: 1 tool updated" || m.Body != "Installed: gh 1.1. 1 update is waiting for you." {
		t.Errorf("berhasil: %+v", m)
	}
	if m := send(2, `"result":"failed","failed":{"name":"gh","from":"1.0","to":"1.1","why":"partial"}`); m.Title != "MacPanel: automatic update failed" || !strings.HasPrefix(m.Body, "Failed: gh. ") {
		t.Errorf("gagal: %+v", m)
	}
	many := strings.TrimSuffix(strings.Repeat(one+",", 8), ",")
	if m := send(3, `"result":"ok","installed":[`+many+`]`); m.Title != "MacPanel: 8 tools updated" || !strings.HasSuffix(m.Body, "+2 more.") {
		t.Errorf("banyak: %+v", m)
	}
	if m := send(4, `"result":"ok","why":"backup","skipped":[`+one+`,`+one+`]`); m.Title != "MacPanel: updates available" || strings.Contains(m.Body, "Tidak") || !strings.HasSuffix(m.Body, "2 updates are waiting for you.") {
		t.Errorf("menunggu: %+v", m)
	}
}
