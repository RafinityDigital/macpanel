package core

import (
	"io"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

// Aksi yang lebih lama dari WriteTimeout server dulu selesai tanpa jawaban: sambungan ditutup dan UI melaporkan gagal.
func TestWriteJSONAnswersAfterServerWriteTimeout(t *testing.T) {
	srv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		time.Sleep(300 * time.Millisecond)
		WriteJSON(w, 200, map[string]bool{"ok": true})
	}))
	srv.Config.WriteTimeout = 100 * time.Millisecond
	srv.Start()
	defer srv.Close()
	r, err := http.Get(srv.URL)
	if err != nil {
		t.Fatalf("jawaban hilang: %v", err)
	}
	defer r.Body.Close()
	if b, _ := io.ReadAll(r.Body); r.StatusCode != 200 || string(b) != "{\"ok\":true}\n" {
		t.Fatalf("%d %q", r.StatusCode, b)
	}
}
