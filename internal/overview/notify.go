package overview

import (
	"context"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Phone notifications through ntfy (https://ntfy.sh or a server of your own). Messages leave this machine, so:
//   - the topic is a secret: stored encrypted (the Keychain key of the panel), never sent back through the API or written to the audit or the log;
//   - the server must be https, without credentials in the URL, and internal addresses (loopback, private, link-local) are refused when the connection is made
//     (not only on input, so that DNS rebinding cannot get past it);
//   - only an admin in a human session with step-up; an API token may never touch it;
//   - the message holds only the title and detail of the alert, no path, IP or secret.

const (
	kEnabled = "notify_enabled"
	kServer  = "notify_server"
	kMin     = "notify_min"
	kTopic   = "notify_topic_enc"
	kState   = "notify_state"
	kLang    = "notify_lang"

	DefaultServer = "https://ntfy.sh"
	debounceTicks = 2             // an alert must be seen in 2 ticks in a row (about 2 minutes)
	remindEvery   = 6 * time.Hour // an important alert that is still active is sent again as a reminder
	maxPerHour    = 12            // hard limit of messages per hour; the rest is held back, not dropped
	tick          = 60 * time.Second
	sendTimeout   = 6 * time.Second
)

var topicRE = regexp.MustCompile(`^[A-Za-z0-9_-]{16,64}$`)

type activeAlert struct {
	Level  string `json:"level"`
	Title  string `json:"title"`
	Seen   int    `json:"seen"`
	SentAt int64  `json:"sent_at"`          // 0 = not sent yet
	Silent bool   `json:"silent,omitempty"` // recorded without a message when first turned on; its recovery sends no message either
	// Code + Args: the recovery message is written in the language set at that moment, not the one set when the alert was sent.
	Code string         `json:"code,omitempty"`
	Args map[string]any `json:"args,omitempty"`
}

type lastResult struct {
	At    int64  `json:"at"`
	OK    bool   `json:"ok"`
	Error string `json:"error,omitempty"`
}

type notifyState struct {
	run    sync.Mutex // one evaluation at a time; guards active and loaded
	active map[string]*activeAlert
	loaded bool

	mu         sync.Mutex // guards the fields below; NOT held while sending, so that the Notifications page does not wait for a silent server
	client     *http.Client
	allowLocal bool // tests only: allow a loopback http server
	fresh      bool // just turned on: start over as if turned on for the first time
	sent       []time.Time
	last       lastResult
	tgLast     lastResult
	tgBase     string // tests only: another address for the Telegram API
}

func ns(a *core.App) *notifyState { return core.Local[notifyState](a, "notify") }

// SetNotifyHTTP replaces the HTTP client and loosens the address validation (tests only).
func SetNotifyHTTP(a *core.App, c *http.Client, allowLocal bool) {
	x := ns(a)
	x.mu.Lock()
	x.client, x.allowLocal = c, allowLocal
	x.mu.Unlock()
}

// SetTelegramBase points the Telegram API at a test server (tests only).
func SetTelegramBase(a *core.App, base string) {
	x := ns(a)
	x.mu.Lock()
	x.tgBase = base
	x.mu.Unlock()
}

func forbiddenIP(ip net.IP) bool {
	return ip.IsLoopback() || ip.IsPrivate() || ip.IsLinkLocalUnicast() || ip.IsLinkLocalMulticast() || ip.IsUnspecified() || ip.IsMulticast()
}

var (
	suffixMu      sync.RWMutex
	localSuffixes = []string{".local", ".lab", ".internal"}
)

// SetLocalSuffixes adds the active local domain suffixes (e.g. .test) to the internal names that are refused for the notification server. The built-in suffixes
// (.local, .lab, .internal) are always refused.
func SetLocalSuffixes(tlds []string) {
	out := []string{".local", ".lab", ".internal"}
	for _, t := range tlds {
		if s := "." + strings.ToLower(strings.TrimPrefix(t, ".")); len(s) > 1 {
			out = append(out, s)
		}
	}
	suffixMu.Lock()
	localSuffixes = out
	suffixMu.Unlock()
}

func internalSuffix(h string) bool {
	suffixMu.RLock()
	defer suffixMu.RUnlock()
	for _, s := range localSuffixes {
		if strings.HasSuffix(h, s) {
			return true
		}
	}
	return false
}

// ValidServer checks the URL of the ntfy server. The actual address is checked again when the connection is made.
func ValidServer(raw string, allowLocal bool) (string, error) {
	raw = strings.TrimSpace(raw)
	u, err := url.Parse(raw)
	if err != nil || u.Host == "" {
		return "", errors.New("alamat server tidak valid")
	}
	if u.User != nil {
		return "", errors.New("alamat server tidak boleh memuat nama pengguna atau kata sandi")
	}
	if u.Scheme != "https" && !(allowLocal && u.Scheme == "http") {
		return "", errors.New("alamat server harus diawali https://")
	}
	if u.RawQuery != "" || u.Fragment != "" {
		return "", errors.New("alamat server tidak boleh memuat query atau fragment")
	}
	if !allowLocal {
		if ip := net.ParseIP(u.Hostname()); ip != nil && forbiddenIP(ip) {
			return "", errors.New("alamat server tidak boleh alamat internal")
		}
		if h := strings.ToLower(u.Hostname()); h == "localhost" || internalSuffix(h) {
			return "", errors.New("alamat server tidak boleh nama internal")
		}
	}
	return strings.TrimRight(u.Scheme+"://"+u.Host+u.Path, "/"), nil
}

func guardedClient() *http.Client {
	d := &net.Dialer{Timeout: 4 * time.Second, Control: func(_, address string, _ syscall.RawConn) error {
		host, _, err := net.SplitHostPort(address)
		if err != nil {
			return err
		}
		if ip := net.ParseIP(host); ip == nil || forbiddenIP(ip) {
			return errors.New("alamat tujuan ditolak (internal)")
		}
		return nil
	}}
	return &http.Client{
		Timeout:       sendTimeout,
		Transport:     &http.Transport{DialContext: d.DialContext, Proxy: nil, MaxIdleConns: 1, TLSHandshakeTimeout: 4 * time.Second},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
}

type config struct {
	Enabled bool
	Server  string
	Min     string
	Topic   string
	Lang    string // message language; always one of those in pushTexts
	Tg      telegram
}

func (c config) ntfy() bool { return c.Enabled && c.Topic != "" }

// on: at least one channel is set up and switched on.
func (c config) on() bool { return c.ntfy() || c.Tg.on() }

func loadConfig(a *core.App) config {
	c := config{Enabled: a.Store.Setting(kEnabled, "") == "1", Server: a.Store.Setting(kServer, DefaultServer), Min: a.Store.Setting(kMin, "bad"), Lang: a.Store.Setting(kLang, defaultLang), Tg: loadTelegram(a)}
	if pushTexts[c.Lang] == nil {
		c.Lang = defaultLang
	}
	if enc := a.Store.Setting(kTopic, ""); enc != "" {
		if b, err := hex.DecodeString(enc); err == nil {
			if p, err := crypto.Open(a.Key, b); err == nil {
				c.Topic = string(p)
			}
		}
	}
	return c
}

func scrub(msg, topic string) string {
	if topic != "" {
		msg = strings.ReplaceAll(msg, topic, "***")
	}
	return store.Clean(msg, 160)
}

// cleanBody: the text of a message without control characters; line breaks stay.
func cleanBody(s string) string {
	lines := strings.Split(s, "\n")
	for i := range lines {
		lines[i] = store.Clean(lines[i], 400)
	}
	out := strings.Join(lines, "\n")
	if len(out) > 1200 {
		out = strings.ToValidUTF8(out[:1200], "")
	}
	return out
}

func levelOK(min, lv string) bool { return lv == "bad" || (min == "warn" && lv == "warn") }

// send sends one message. The error never contains the topic.
func send(cl *http.Client, allow bool, c config, title, body, level string) error {
	if cl == nil {
		cl = guardedClient()
	}
	srv, err := ValidServer(c.Server, allow)
	if err != nil {
		return err
	}
	req, err := http.NewRequest("POST", srv+"/"+url.PathEscape(c.Topic), strings.NewReader(cleanBody(body)))
	if err != nil {
		return errors.New("permintaan tidak valid")
	}
	req.Header.Set("Title", store.Clean(title, 120))
	prio := "default"
	if level == "bad" {
		prio = "high"
	}
	req.Header.Set("Priority", prio)
	req.Header.Set("Tags", map[string]string{"bad": "rotating_light", "warn": "warning", "ok": "white_check_mark", "test": "bell", "week": "calendar"}[level])
	req.Header.Set("User-Agent", "macpanel")
	resp, err := cl.Do(req)
	if err != nil {
		return errors.New("gagal terhubung ke server notifikasi: " + scrub(err.Error(), c.Topic))
	}
	defer func() { _ = resp.Body.Close() }()
	_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 1024))
	if resp.StatusCode/100 != 2 {
		return fmt.Errorf("server notifikasi menjawab HTTP %d", resp.StatusCode)
	}
	return nil
}

func (x *notifyState) record(now time.Time, err error, topic string) {
	x.last = lastResult{At: now.Unix(), OK: err == nil}
	if err != nil {
		x.last.Error = scrub(err.Error(), topic)
	}
}

func (x *notifyState) count(now time.Time) {
	x.mu.Lock()
	x.sent = append(x.sent, now)
	x.mu.Unlock()
}

// broadcast sends one message through every channel that is on. It succeeded when one of them took it: repeating it for the other would send it twice to the
// first. The result of each channel is on its card.
func (x *notifyState) broadcast(a *core.App, c config, now time.Time, title, body, level string) error {
	var ntfy, tg error
	if c.ntfy() {
		ntfy = x.deliver(c, now, title, body, level)
	}
	if c.Tg.on() {
		tg = x.tgSend(a, c.Tg, tgMark[level]+title, body)
		x.recordTg(now, tg, c.Tg.Token)
		if tg == nil && (!c.ntfy() || ntfy != nil) {
			x.count(now)
		}
	}
	if (c.ntfy() && ntfy == nil) || (c.Tg.on() && tg == nil) {
		return nil
	}
	return errors.Join(ntfy, tg)
}

// tgMark: ntfy shows the level as an icon of its own, Telegram has only the text.
var tgMark = map[string]string{"bad": "\U0001F6A8 ", "warn": "\u26A0\uFE0F ", "ok": "\u2705 "}

// deliver sends one message to ntfy and records the result. Only what was sent counts against the hourly quota: a short internet outage must not hold alerts back for
// up to an hour afterwards.
func (x *notifyState) deliver(c config, now time.Time, title, body, level string) error {
	x.mu.Lock()
	cl, allow := x.client, x.allowLocal
	x.mu.Unlock()
	err := send(cl, allow, c, title, body, level)
	x.mu.Lock()
	defer x.mu.Unlock()
	x.record(now, err, c.Topic)
	if err == nil {
		x.sent = append(x.sent, now)
	}
	return err
}

func (x *notifyState) rateOK(now time.Time) bool {
	x.mu.Lock()
	defer x.mu.Unlock()
	cut := now.Add(-time.Hour)
	k := x.sent[:0]
	for _, t := range x.sent {
		if t.After(cut) {
			k = append(k, t)
		}
	}
	x.sent = k
	return len(x.sent) < maxPerHour
}

func saveState(a *core.App, x *notifyState) {
	b, err := json.Marshal(x.active)
	if err == nil {
		_ = a.Store.SetSetting(kState, string(b))
	}
}

// load prepares the stored state. Called with x.run locked.
func (x *notifyState) load(a *core.App) {
	x.mu.Lock()
	fresh := x.fresh
	x.fresh = false
	x.mu.Unlock()
	if x.loaded && !fresh {
		return
	}
	x.loaded = true
	x.active = map[string]*activeAlert{}
	if raw := a.Store.Setting(kState, ""); raw != "" {
		_ = json.Unmarshal([]byte(raw), &x.active)
	}
	if x.active == nil {
		x.active = map[string]*activeAlert{}
	}
}

// byUrgency: the important ones first, so that ordinary alerts do not use up the hourly quota.
func byUrgency(cur map[string]Alert) []Alert {
	out := make([]Alert, 0, len(cur))
	for _, al := range cur {
		out = append(out, al)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Level != out[j].Level {
			return out[i].Level == "bad"
		}
		return out[i].ID < out[j].ID
	})
	return out
}

// NotifyTick evaluates the alerts and sends what is needed. Called every minute by RunNotify.
func NotifyTick(a *core.App, now time.Time) {
	c := loadConfig(a)
	x := ns(a)
	x.run.Lock()
	defer x.run.Unlock()
	x.load(a)
	if !c.on() {
		return
	}
	list, _ := CurrentAlerts(a)
	all, cur := map[string]bool{}, map[string]Alert{} // everything that is active, and what reaches the minimum level
	for _, al := range list {
		if al.Local {
			continue
		}
		all[al.ID] = true
		if levelOK(c.Min, al.Level) {
			cur[al.ID] = al
		}
	}
	// Turned on for the first time: alerts that already exist are recorded without being sent (to avoid a flood of old messages).
	if a.Store.Setting(kState, "") == "" && len(x.active) == 0 {
		for id, al := range cur {
			x.active[id] = &activeAlert{Level: al.Level, Title: al.Title, Seen: debounceTicks, SentAt: now.Unix(), Silent: true}
		}
		saveState(a, x)
		return
	}
	changed, down := false, false // down: the server did not answer in this tick; the rest waits for the next tick
	for _, al := range byUrgency(cur) {
		st := x.active[al.ID]
		if st == nil {
			st = &activeAlert{}
			x.active[al.ID] = st
			changed = true
		}
		st.Seen++
		st.Title, st.Code, st.Args = al.Title, al.Code, al.Args
		if st.SentAt == 0 { // the sent level changes only when a worse message goes out: going up and down around the limit is not a new event
			st.Level = al.Level
		}
		due := st.SentAt == 0 && st.Seen >= debounceTicks
		escalated := st.SentAt != 0 && st.Level == "warn" && al.Level == "bad"
		// The result of a cron job cannot change before its next run, and a task that calls `lab` only when somebody edits it: saying it again every few hours of
		// the day tells nothing new. An isolated site that is down stays down until somebody looks at it.
		remind := st.SentAt != 0 && al.Level == "bad" && al.Code != "task.cron" && al.Code != "task.old" && al.Code != boxDown && now.Unix()-st.SentAt >= int64(remindEvery.Seconds())
		if !(due || escalated || remind) || down || !x.rateOK(now) { // what was held back is tried again on the next tick
			continue
		}
		title, detail := alertText(c.Lang, al.Code, al.Args, al.Title, al.Detail)
		if x.broadcast(a, c, now, "MacPanel: "+title, detail, al.Level) != nil {
			down = true
			continue
		}
		st.Level, st.SentAt, st.Silent = al.Level, now.Unix(), false
		changed = true
	}
	for id, st := range x.active {
		if _, still := cur[id]; still || (all[id] && st.SentAt != 0) {
			continue // dropping below the minimum level is not a recovery
		}
		if st.SentAt != 0 && !st.Silent {
			if down || !x.rateOK(now) {
				continue // stays recorded as active and is tried again
			}
			title, _ := alertText(c.Lang, st.Code, st.Args, st.Title, "")
			if x.broadcast(a, c, now, mustText(c.Lang, "push.recovered.t", map[string]any{"title": title}), mustText(c.Lang, "push.recovered.d", nil), "ok") != nil {
				down = true
				continue
			}
		}
		delete(x.active, id)
		changed = true
	}
	if changed {
		saveState(a, x)
	}
}

func RunNotify(ctx context.Context, a *core.App) {
	tk := time.NewTicker(tick)
	defer tk.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case now := <-tk.C:
			NotifyTick(a, now)
			AutoUpdateTick(a, now)
			WeeklyTick(a, a.Now())
		}
	}
}

// notifyCode: the translation key for NotifyHint ("panel" = no outgoing messages, "ntfy:<host>", "telegram", or "both:<host>").
func notifyCode(a *core.App) string {
	switch c := loadConfig(a); {
	case c.ntfy() && c.Tg.on():
		return "both:" + hostOf(c.Server)
	case c.ntfy():
		return "ntfy:" + hostOf(c.Server)
	case c.Tg.on():
		return "telegram"
	}
	return "panel"
}

// NotifyHint: the note on the Alerts card; it must be honest about whether messages go out.
func NotifyHint(a *core.App) string {
	switch c := loadConfig(a); {
	case c.ntfy() && c.Tg.on():
		return "juga dikirim lewat ntfy (" + hostOf(c.Server) + ") dan Telegram"
	case c.ntfy():
		return "juga dikirim ke ponsel lewat ntfy (" + hostOf(c.Server) + ")"
	case c.Tg.on():
		return "juga dikirim lewat Telegram"
	}
	return "hanya ditampilkan di panel; tidak ada pesan keluar"
}

func hostOf(raw string) string {
	if u, err := url.Parse(raw); err == nil && u.Host != "" {
		return u.Host
	}
	return "server ntfy"
}

// ---------- API (admin, human session, step-up for changes) ----------

func NotifyGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	c := loadConfig(a)
	x := ns(a)
	x.mu.Lock()
	last := x.last
	x.mu.Unlock()
	lang := c.Lang
	if c.Topic == "" && a.Store.Setting(kLang, "") == "" {
		lang = "" // never set: the card offers the language in use
	}
	core.WriteJSON(w, 200, map[string]any{"enabled": c.Enabled, "server": c.Server, "min": c.Min, "lang": lang, "topic_set": c.Topic != "", "last": last, "default_server": DefaultServer, "telegram": telegramView(a)})
}

func NotifySet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	var in struct {
		Enabled    *bool
		Server     *string
		Min        *string
		Topic      *string
		Lang       *string
		ClearTopic bool `json:"clear_topic"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	x := ns(a)
	x.mu.Lock()
	allow := x.allowLocal
	x.mu.Unlock()
	if in.Server != nil {
		v, err := ValidServer(*in.Server, allow)
		if err != nil {
			core.WriteError(w, 400, err.Error())
			return
		}
		in.Server = &v
	}
	if in.Min != nil && *in.Min != "bad" && *in.Min != "warn" {
		core.WriteError(w, 400, "tingkat: bad atau warn")
		return
	}
	if in.Lang != nil && pushTexts[*in.Lang] == nil {
		core.WriteError(w, 400, "kode bahasa tidak valid")
		return
	}
	if in.Topic != nil && !topicRE.MatchString(*in.Topic) {
		core.WriteError(w, 400, "topik: 16-64 karakter huruf, angka, _ atau - (pilih yang sulit ditebak; topik berfungsi seperti kata sandi)")
		return
	}
	if in.Enabled != nil && *in.Enabled {
		has := loadConfig(a).Topic != "" || (in.Topic != nil && !in.ClearTopic)
		if !has {
			core.WriteError(w, 400, "isi topik dulu sebelum menyalakan notifikasi")
			return
		}
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	var ch []string
	var bad error
	set := func(k, v string) { bad = errors.Join(bad, a.Store.SetSetting(k, v)) }
	if in.Server != nil {
		set(kServer, *in.Server)
		ch = append(ch, "server")
	}
	if in.Min != nil {
		set(kMin, *in.Min)
		ch = append(ch, "tingkat="+*in.Min)
	}
	if in.Lang != nil {
		set(kLang, *in.Lang)
		ch = append(ch, "bahasa="+*in.Lang)
	}
	if in.ClearTopic {
		set(kTopic, "")
		set(kEnabled, "")
		ch = append(ch, "topik dihapus", "nonaktif")
	} else if in.Topic != nil {
		enc, err := crypto.Seal(a.Key, []byte(*in.Topic))
		if err != nil {
			core.WriteError(w, 500, "gagal menyimpan topik")
			return
		}
		set(kTopic, hex.EncodeToString(enc))
		ch = append(ch, "topik diganti")
	}
	if in.Enabled != nil && !in.ClearTopic {
		v := ""
		if *in.Enabled {
			v = "1"
			if !loadConfig(a).on() { // the state from before it was off is stale: no old "recovered", no flood of existing alerts
				set(kState, "")
				x.mu.Lock()
				x.fresh = true
				x.mu.Unlock()
			}
		}
		set(kEnabled, v)
		ch = append(ch, map[bool]string{true: "aktif", false: "nonaktif"}[*in.Enabled])
	}
	if len(ch) == 0 {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	if bad != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "notify_config", strings.Join(ch, ", "), a.ClientIP(r), a.Now())
	NotifyGet(a, w, r, ss)
}

func NotifyTest(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	c := loadConfig(a)
	if c.Topic == "" {
		core.WriteError(w, 400, "isi topik dulu")
		return
	}
	x := ns(a)
	if !x.rateOK(a.Now()) {
		core.WriteError(w, 429, "terlalu banyak pesan dalam satu jam")
		return
	}
	err := x.deliver(c, a.Now(), mustText(c.Lang, "push.test.t", nil), mustText(c.Lang, "push.test.d", nil), "test")
	a.Store.Audit(ss.User, "notify_test", map[bool]string{true: "ok", false: "gagal"}[err == nil], a.ClientIP(r), a.Now())
	if err != nil {
		core.WriteJSON(w, 200, map[string]any{"ok": false, "error": scrub(err.Error(), c.Topic)})
		return
	}
	core.WriteJSON(w, 200, map[string]any{"ok": true})
}
