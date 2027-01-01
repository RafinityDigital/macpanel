package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"
)

// The process as macpanel starts it, with the rules that are built in. What sets them off are the harmless samples of `macpanel waf test`.
func TestInspectAsARealProcess(t *testing.T) {
	dir, err := os.MkdirTemp("", "in") // t.TempDir is too long for a socket on macOS
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.RemoveAll(dir) })
	conf, log, run := filepath.Join(dir, "c.json"), filepath.Join(dir, "log"), filepath.Join(dir, "run")
	if err := os.Mkdir(run, 0o700); err != nil {
		t.Fatal(err)
	}
	put := func(site, more string) {
		t.Helper()
		if err := os.WriteFile(conf, []byte(`{"v":1,"limit":131072,"sites":{"`+site+`":{"profile":"common","allow":[]}}`+more+`}`), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	put("toko", "")
	var said bytes.Buffer
	c := exec.Command(self, "inspect", "--config", conf, "--log", log, "--run", run)
	c.Env, c.Stdout, c.Stderr = cliEnv(t), &said, &said
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = c.Process.Kill() })
	do := func(socket, method, target, kind, body string, headers ...string) (code int, to, text string, err error) {
		client := http.Client{Timeout: 30 * time.Second, Transport: &http.Transport{DisableKeepAlives: true, DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			var d net.Dialer
			return d.DialContext(ctx, "unix", filepath.Join(run, socket))
		}}}
		r, err := http.NewRequestWithContext(t.Context(), method, "http://toko.contoh.com"+target, strings.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		r.Header.Set("X-Mp-Site", "toko")
		r.Header.Set("X-Mp-Ip", "203.0.113.7")
		if kind != "" {
			r.Header.Set("Content-Type", kind)
		}
		for i := 0; i < len(headers); i += 2 {
			r.Header.Set(headers[i], headers[i+1])
		}
		a, err := client.Do(r)
		if err != nil {
			return 0, "", "", err
		}
		defer a.Body.Close()
		b, err := io.ReadAll(a.Body)
		return a.StatusCode, a.Header.Get("X-Accel-Redirect"), string(b), err
	}
	status := func() (s struct {
		Config, Engine, Crs, Error string
		Checked, Blocked, Would    int
		Pass                       map[string]struct{ Asked int }
	}) {
		_, _, b, err := do("status.sock", "GET", "/", "", "")
		if err == nil {
			err = json.Unmarshal([]byte(b), &s)
		}
		if err != nil {
			s.Error = err.Error()
		}
		return s
	}
	until := func(what string, ok func() bool) {
		t.Helper()
		for end := time.Now().Add(30 * time.Second); !ok(); time.Sleep(20 * time.Millisecond) {
			if time.Now().After(end) {
				t.Fatalf("waited too long for %s: %s", what, said.String())
			}
		}
	}
	until("the start", func() bool { return status().Error == "" })

	// A password that sets off a rule, in every place where something can be sent.
	const secret = "KucingHitam77"
	const loud = secret + "<script>"
	esc := url.QueryEscape
	form := "application/x-www-form-urlencoded"
	for name, a := range map[string][]string{
		"form":          {"POST", "/masuk", form, "email=budi%40contoh.com&password=" + esc(loud)},
		"JSON":          {"POST", "/masuk", "application/json", `{"password":"` + loud + `"}`},
		"broken JSON":   {"POST", "/masuk", "application/json", `{"password":"` + loud},
		"address":       {"GET", "/masuk?password=" + esc(loud), "", ""},
		"cookie":        {"GET", "/masuk", "", "", "Cookie", "sandi=" + loud},
		"browser":       {"GET", "/masuk", "", "", "User-Agent", loud},
		"plain text":    {"POST", "/masuk", "text/plain", loud},
		"without name":  {"POST", "/masuk", form, esc(loud)},
		"path":          {"GET", "/reset-password/" + secret + "a1b2c3d4", "", "", "User-Agent", "sqlmap"},
		"file name":     {"POST", "/unggah", "multipart/form-data; boundary=x", "--x\r\nContent-Disposition: form-data; name=\"a\"; filename=\"" + secret + ".php\"\r\n\r\nisi\r\n--x--\r\n"},
		"broken header": {"POST", "/masuk", "multipart/form-data; boundary=x; charset=" + secret, "--x\r\n" + loud},
	} {
		if code, to, b, err := do("ask.sock", a[0], a[1], a[2], a[3], a[4:]...); err != nil || code != 403 || to != "" || b != "" {
			t.Errorf("%s: %d %q %q %v", name, code, to, b, err)
		}
		if code, _, _, err := do("log.sock", a[0], a[1], a[2], a[3], a[4:]...); err != nil || code != 204 {
			t.Errorf("%s: %d %v", name, code, err)
		}
	}
	if code, to, _, err := do("ask.sock", "POST", "/masuk", form, "email=budi%40contoh.com&password="+secret); err != nil || code != 200 || to != "@mp_site" {
		t.Errorf("an ordinary login: %d %q %v", code, to, err)
	}
	until("the copies", func() bool { return status().Checked == 23 })
	s := status()
	if s.Blocked != 11 || s.Would != 11 || !strings.HasPrefix(s.Crs, "4.25.") {
		t.Errorf("%+v", s)
	}

	// toko goes to another kind of protection: its forms are not looked at any more, and it shows its check page.
	if code, _, _, err := do("pass.sock", "GET", "/.macpanel/check", "", ""); err != nil || code != 404 {
		t.Errorf("a site without a check page: %d %v", code, err)
	}
	key := strings.Repeat("0a1b2c3d", 8)
	put("kedai", `,"pass":{"toko":{"key":"`+key+`","since":1798800000}}`)
	if err := c.Process.Signal(syscall.SIGHUP); err != nil {
		t.Fatal(err)
	}
	until("the new settings", func() bool { return status().Config != s.Config })
	if code, _, _, err := do("ask.sock", "POST", "/masuk", form, "password="+esc(loud)); err != nil || code != 200 {
		t.Errorf("the site is not in the settings any more: %d %v", code, err)
	}
	if code, _, b, err := do("pass.sock", "GET", "/.macpanel/check", "", ""); err != nil || code != 200 || !strings.Contains(b, `"b":13`) || status().Pass["toko"].Asked != 1 {
		t.Errorf("a question for the check page: %d %q %v, %+v", code, b, err, status())
	}
	if code, _, b, err := do("pass.sock", "POST", "/.macpanel/check", "application/json", `{"c":"`+secret+`","n":1}`); err != nil || code != 403 || strings.Contains(b, secret) {
		t.Errorf("a wrong answer: %d %q %v", code, b, err)
	}

	if err := c.Process.Signal(syscall.SIGTERM); err != nil {
		t.Fatal(err)
	}
	if err := c.Wait(); err != nil {
		t.Errorf("it did not end in peace: %v", err)
	}
	if left, _ := os.ReadDir(run); len(left) != 0 {
		t.Errorf("left behind: %v", left)
	}
	b, err := os.ReadFile(log)
	if err != nil || bytes.Count(b, []byte("\n")) != 22 {
		t.Errorf("%v, %d lines in the log", err, bytes.Count(b, []byte("\n")))
	}
	for where, text := range map[string]string{"log": string(b), "output": said.String()} {
		if strings.Contains(strings.ToLower(text), strings.ToLower(secret)) || strings.Contains(text, "script>") || strings.Contains(text, "003c") || strings.Contains(text, key) {
			t.Errorf("what was sent, or the key, is in the %s:\n%s", where, text)
		}
	}
	if said.Len() != 0 {
		t.Errorf("it is not silent: %s", said.String())
	}
}

func TestInspectSaysWhatItNeeds(t *testing.T) {
	for _, args := range [][]string{{"inspect"}, {"inspect", "--config", "a"}, {"inspect", "--config", "a", "--log", "b", "--run", "c", "d"}, {"inspect", "--lain"}} {
		c := exec.Command(self, args...)
		c.Env = cliEnv(t, "MACPANEL_LANG=en")
		b, err := c.CombinedOutput()
		if err == nil || c.ProcessState.ExitCode() != 2 || indonesian.Match(b) {
			t.Errorf("%v: %v %s", args, err, b)
		}
	}
	dir := t.TempDir()
	c := exec.Command(self, "inspect", "--config", dir+"/c", "--log", dir+"/l", "--run", dir+"/none")
	c.Env = cliEnv(t)
	if b, err := c.CombinedOutput(); err == nil || c.ProcessState.ExitCode() != 1 || !strings.Contains(string(b), "not a folder") {
		t.Errorf("%v %s", err, b)
	}
}
