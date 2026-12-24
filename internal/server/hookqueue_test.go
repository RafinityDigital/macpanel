package server_test

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Push yang datang selagi deploy berjalan, atau dalam jeda minimal, dulu dibuang: situs tertinggal di commit lama sampai ada push berikutnya.
func TestWebhookRemembersOnePushWhileBusy(t *testing.T) {
	old := deploy.HookWait
	t.Cleanup(func() { deploy.HookWait = old })
	waits := make(chan time.Duration, 10)
	release := make(chan struct{})
	deploy.HookWait = func(d time.Duration) { waits <- d; <-release }

	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	sec := testenv.SetupHook(t, o)
	runs := func() int { return strings.Count(o.Calls(), "CALL:[deploy][run][demo]") }
	send := func(n int) string {
		body := fmt.Sprintf(`{"ref":"refs/heads/main","after":"%07x"}`, n)
		w := o.Hook("demo", body, testenv.Sign(sec, body), "push", fmt.Sprintf("q%d", n), "1.1.1.1")
		if w.Code != 202 {
			t.Fatalf("push %d: %d %s", n, w.Code, w.Body.String())
		}
		return w.Body.String()
	}

	o.App.Mu.Lock() // pekerjaan lain memegang giliran: deploy pertama tercatat berjalan tetapi belum selesai
	var first struct{ Job int64 }
	if json.Unmarshal([]byte(send(1)), &first); first.Job == 0 {
		t.Fatal("push pertama harus menjadi job")
	}
	for n := 2; n <= 4; n++ {
		if r := send(n); !strings.Contains(r, "queued") {
			t.Fatalf("push %d selagi sibuk harus diingat: %s", n, r)
		}
	}
	o.App.Mu.Unlock()
	if d := <-waits; d != deploy.HookMinGap {
		t.Fatalf("deploy susulan harus menghormati jeda, menunggu %v", d)
	}
	if runs() != 1 {
		t.Fatalf("susulan jalan sebelum jedanya habis: %d", runs())
	}
	close(release)
	o.App.BG.Wait()
	if runs() != 2 {
		t.Fatalf("tiga push selagi sibuk = tepat SATU deploy susulan, dapat %d kali jalan", runs())
	}
	if j := o.Do("GET", "/api/jobs", "", o.Cookie, "", nil).Body.String(); !strings.Contains(j, "0000004") || strings.Contains(j, "0000003") {
		t.Errorf("susulan harus membawa commit terbaru: %s", j)
	}

	// Dalam jeda minimal setelah selesai: diingat juga. Webhook yang dimatikan selagi menunggu tidak dijalankan.
	release = make(chan struct{})
	if r := send(5); !strings.Contains(r, "queued") {
		t.Fatalf("push dalam jeda: %s", r)
	}
	<-waits
	o.Stepup()
	o.Post("/api/sites/demo/hook", `{"enabled":false,"branch":"main","steps":["git_pull"]}`)
	close(release)
	o.App.BG.Wait()
	if runs() != 2 {
		t.Fatalf("webhook sudah dimatikan, tetapi deploy tetap jalan")
	}
}
