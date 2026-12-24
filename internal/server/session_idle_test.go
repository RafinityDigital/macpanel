package server_test

import (
	"encoding/json"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const idlePath = "/api/security/session-idle"

func TestSessionIdleNeedsAdminPasswordAndAKnownChoice(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if c, b := o.Post(idlePath, `{"minutes":60}`); c != 403 || !strings.Contains(b, "password_reverification_required") {
		t.Fatalf("tanpa kata sandi ulang: %d %s", c, b)
	}
	o.Stepup()
	for _, bad := range []string{`{"minutes":45}`, `{"minutes":0}`, `{"minutes":-1}`, `{"minutes":1000000}`, `{}`} {
		if c, b := o.Post(idlePath, bad); c != 400 || !strings.Contains(b, "err.auth.idle_choice") {
			t.Errorf("%s: %d %s", bad, c, b)
		}
	}
	if o.App.Store.IdleTTL() != store.DefaultIdle {
		t.Fatalf("permintaan yang ditolak mengubah batas menjadi %s", o.App.Store.IdleTTL())
	}
	tok, _ := o.MkToken("full")
	if c, _ := o.Bearer("POST", idlePath, `{"minutes":60}`, tok); c != 403 {
		t.Errorf("token API boleh mengubah lama sesi: %d", c)
	}
	// akun hanya-baca
	if !o.App.Store.CreateAccount("tamu", "x", []byte{0}, "viewer", o.Now.Unix()) {
		t.Fatal("akun")
	}
	u := o.App.Store.GetUser("tamu")
	_, _ = o.App.Store.DB.Exec("UPDATE users SET must_change=0 WHERE id=?", u.ID)
	ck, ss := o.App.Store.NewSession(u.ID, "full", o.Now)
	o.App.Store.SetStepUp(ss.ID, o.Now.Add(time.Hour))
	if c, b := o.As(ck, ss.CSRF, "POST", idlePath, `{"minutes":60}`); c != 403 {
		t.Errorf("akun hanya-baca: %d %s", c, b)
	}
	if c, b := o.Post(idlePath, `{"minutes":60}`); c != 200 || !strings.Contains(b, `"idle_minutes":60`) {
		t.Fatalf("sah: %d %s", c, b)
	}
	found := false
	for _, r := range o.App.Store.RecentAudit(20) {
		found = found || (r.Action == "session_idle" && r.Detail == "30 -> 60 menit" && r.User == "admin")
	}
	if !found {
		t.Error("perubahan tidak tercatat di aktivitas")
	}
}

// Batas baru berlaku untuk sesi yang sedang berjalan, di akun mana pun, dan UI membacanya dari jawaban mana saja.
func TestSessionIdleAppliesToRunningSessionsOfEveryAccount(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if !o.App.Store.CreateAccount("tamu", "x", []byte{0}, "viewer", o.Now.Unix()) {
		t.Fatal("akun")
	}
	u := o.App.Store.GetUser("tamu")
	_, _ = o.App.Store.DB.Exec("UPDATE users SET must_change=0 WHERE id=?", u.ID)
	guest, _ := o.App.Store.NewSession(u.ID, "full", o.Now)
	idle := func(ck string, sec int) (int, string, string) {
		w := o.Do("GET", "/api/me/sessions", "", ck, "", map[string]string{"X-Idle": strconv.Itoa(sec)})
		return w.Code, w.Header().Get("X-Idle-Limit"), w.Body.String()
	}
	if c, lim, _ := idle(guest, 0); c != 200 || lim != "1800" {
		t.Fatalf("bawaan: %d %q", c, lim)
	}
	o.Stepup()
	if c, b := o.Post(idlePath, `{"minutes":15}`); c != 200 {
		t.Fatalf("simpan: %d %s", c, b)
	}
	o.Now = o.Now.Add(14 * time.Minute)
	c, lim, body := idle(guest, 14*60)
	var got struct {
		Idle    int   `json:"idle_minutes"`
		Choices []int `json:"idle_choices"`
	}
	if json.Unmarshal([]byte(body), &got) != nil || c != 200 || lim != "900" || got.Idle != 15 || len(got.Choices) != len(store.IdleChoices) {
		t.Fatalf("batas baru tidak terlihat sesi lain: %d %q %s", c, lim, body)
	}
	o.Now = o.Now.Add(time.Minute)
	if c, _, _ := idle(guest, 15*60); c != 401 {
		t.Fatalf("sesi akun lain tidak berakhir pada batas baru: %d", c)
	}
}

func TestTwelveHourIdleStillEndsAtTheAbsoluteLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	if c, b := o.Post(idlePath, `{"minutes":720}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	start := o.Now
	for o.Now.Sub(start) < store.AbsTTL-time.Hour {
		o.Now = o.Now.Add(time.Hour)
		w := o.Do("GET", "/api/me", "", o.Cookie, "", nil)
		if w.Code != 200 {
			t.Fatalf("berakhir setelah %s", o.Now.Sub(start))
		}
		if left := w.Header().Get("X-Session-Left"); left != strconv.Itoa(int((store.AbsTTL - o.Now.Sub(start)).Seconds())) {
			t.Fatalf("sisa sesi setelah %s: %q", o.Now.Sub(start), left)
		}
	}
	o.Now = start.Add(store.AbsTTL)
	if w := o.Do("GET", "/api/me", "", o.Cookie, "", nil); w.Code != 401 {
		t.Fatalf("batas mutlak: %d", w.Code)
	}
}

// Header batas sesi hanya untuk sesi browser yang sudah masuk penuh.
func TestSessionHeadersOnlyForSignedInBrowsers(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	tok, _ := o.MkToken("read")
	for name, h := range map[string]map[string]string{"tanpa sesi": nil, "token API": {"Authorization": "Bearer " + tok}} {
		w := o.Do("GET", "/api/me", "", "", "", h)
		if v := w.Header().Get("X-Idle-Limit") + w.Header().Get("X-Session-Left"); v != "" {
			t.Errorf("%s: %q", name, v)
		}
	}
}

// Pekerjaan panjang milik server, bukan milik sesinya: sesi yang berakhir di tengah jalan tidak menghentikannya, dan hasilnya terbaca setelah masuk lagi.
func TestLongJobOutlivesTheSession(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.App.StartAsync(&store.Session{User: "lain"}, "", "tahan", "", []string{"update", "apply", "zz-slow"}, "") // menahan antrean 2 detik
	c, b := o.Post("/api/php/8.4/install", `{}`)
	if c != 202 {
		t.Fatalf("mulai: %d %s", c, b)
	}
	id := testenv.JobID(t, b)
	if _, err := o.App.Store.DB.Exec("UPDATE sessions SET last_seen=0"); err != nil { // tidak disentuh sejak lama
		t.Fatal(err)
	}
	if w := o.Do("GET", "/api/me", "", o.Cookie, "", nil); w.Code != 401 {
		t.Fatalf("sesi harus sudah berakhir: %d", w.Code)
	}
	if j := o.App.Store.GetJob(id); j.Status != store.JobQueued && j.Status != "berjalan" {
		t.Fatalf("sesi berakhir setelah pekerjaannya selesai (%s): tes ini tidak membuktikan apa pun", j.Status)
	}
	if j := o.WaitJob(id); j.Status != "ok" || !strings.Contains(j.Output, "ok php install") {
		t.Fatalf("pekerjaan terputus: %+v", j)
	}
	ck, _, _ := o.Login(o.Code(1))
	w := o.Do("GET", "/api/jobs/"+strconv.FormatInt(id, 10), "", ck, "", nil)
	if w.Code != 200 || !strings.Contains(w.Body.String(), "ok php install") {
		t.Fatalf("hasil tidak terbaca setelah masuk lagi: %d %s", w.Code, w.Body)
	}
}
