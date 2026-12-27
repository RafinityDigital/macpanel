package overview

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Alerts through a Telegram bot, next to ntfy or instead of it. The rules are those of notify.go. The token of the bot is the secret here: whoever has it can
// read what is written to the bot. It is part of every address of the Telegram API, so an error of the HTTP client never leaves this file as it is.

const (
	kTgEnabled = "notify_tg_enabled"
	kTgToken   = "notify_tg_token_enc"
	kTgBot     = "notify_tg_bot"  // user name of the bot, public
	kTgChat    = "notify_tg_chat" // id of the chat
	kTgName    = "notify_tg_name" // its title, only to show

	telegramAPI = "https://api.telegram.org"
)

var (
	tgTokenRE = regexp.MustCompile(`^[0-9]{6,12}:[A-Za-z0-9_-]{30,50}$`)
	tgChatRE  = regexp.MustCompile(`^-?[1-9][0-9]{0,18}$`)
)

type telegram struct {
	Enabled                bool
	Token, Bot, Chat, Name string
}

func (t telegram) on() bool { return t.Enabled && t.Token != "" && t.Chat != "" }

func loadTelegram(a *core.App) telegram {
	t := telegram{Enabled: a.Store.Setting(kTgEnabled, "") == "1", Bot: a.Store.Setting(kTgBot, ""), Chat: a.Store.Setting(kTgChat, ""), Name: a.Store.Setting(kTgName, "")}
	if b, err := hex.DecodeString(a.Store.Setting(kTgToken, "")); err == nil && len(b) > 0 {
		if p, err := crypto.Open(a.Key, b); err == nil {
			t.Token = string(p)
		}
	}
	return t
}

// tgError: what Telegram answered. moved is the new id of a group that became a supergroup.
type tgError struct {
	err   error
	moved int64
}

func (e *tgError) Error() string { return e.err.Error() }

// tgCall calls one method of the bot API and decodes "result" into out.
func (x *notifyState) tgCall(token, method string, in, out any) error {
	x.mu.Lock()
	cl, base := x.client, x.tgBase
	x.mu.Unlock()
	if cl == nil {
		cl = guardedClient()
	}
	if base == "" {
		base = telegramAPI
	}
	body, err := json.Marshal(in)
	if err != nil {
		return errors.New("permintaan tidak valid")
	}
	req, err := http.NewRequest("POST", base+"/bot"+token+"/"+method, bytes.NewReader(body))
	if err != nil {
		return errors.New("permintaan tidak valid")
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("User-Agent", "macpanel")
	resp, err := cl.Do(req)
	if err != nil {
		return errors.New("Telegram tidak bisa dihubungi; periksa internet atau proxy") //nolint:staticcheck // a name
	}
	defer func() { _ = resp.Body.Close() }()
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	var r struct {
		OK          bool            `json:"ok"`
		Code        int             `json:"error_code"`
		Description string          `json:"description"`
		Result      json.RawMessage `json:"result"`
		Parameters  struct {
			Moved int64 `json:"migrate_to_chat_id"`
		} `json:"parameters"`
	}
	if json.Unmarshal(raw, &r) != nil {
		return fmt.Errorf("Telegram menjawab HTTP %d", resp.StatusCode) //nolint:staticcheck // a name
	}
	switch {
	case r.OK && out == nil:
		return nil
	case r.OK && json.Unmarshal(r.Result, out) == nil:
		return nil
	case r.Code == 401 || r.Code == 404:
		return errors.New("token bot ditolak Telegram; salin lagi dari BotFather")
	case r.Code == 409:
		return errors.New("bot ini sudah dipakai program lain (webhook atau getUpdates); buat bot baru untuk panel")
	case r.Code == 403:
		return errors.New("bot tidak boleh menulis ke chat ini; tekan Start di bot atau masukkan lagi ke grupnya")
	}
	return &tgError{err: fmt.Errorf("Telegram menolak: %s", scrub(r.Description, token)), moved: r.Parameters.Moved} //nolint:staticcheck // a name
}

func (x *notifyState) tgSend(a *core.App, t telegram, title, body string) error {
	text := store.Clean(title, 120)
	if body = store.Clean(body, 400); body != "" {
		text += "\n" + body
	}
	msg := map[string]any{"chat_id": t.Chat, "text": text, "link_preview_options": map[string]any{"is_disabled": true}}
	err := x.tgCall(t.Token, "sendMessage", msg, nil)
	var te *tgError
	if errors.As(err, &te) && te.moved != 0 { // the group became a supergroup; its old id never works again
		msg["chat_id"] = strconv.FormatInt(te.moved, 10)
		if err = x.tgCall(t.Token, "sendMessage", msg, nil); err == nil {
			_ = a.Store.SetSetting(kTgChat, strconv.FormatInt(te.moved, 10))
		}
	}
	return err
}

func (x *notifyState) recordTg(now time.Time, err error, token string) {
	x.mu.Lock()
	defer x.mu.Unlock()
	x.tgLast = lastResult{At: now.Unix(), OK: err == nil}
	if err != nil {
		x.tgLast.Error = scrub(err.Error(), token)
	}
}

type tgChat struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Type string `json:"type"` // private, group, supergroup, channel
}

// tgChats: the chats that wrote to the bot, or that it was added to, in the last 24 hours (Telegram keeps nothing older). The newest first.
func (x *notifyState) tgChats(token string) ([]tgChat, error) {
	type chat struct {
		ID                                 int64
		Type, Title, Username, First, Last string
	}
	type wrap struct {
		Chat struct {
			ID       int64  `json:"id"`
			Type     string `json:"type"`
			Title    string `json:"title"`
			Username string `json:"username"`
			First    string `json:"first_name"`
			Last     string `json:"last_name"`
		} `json:"chat"`
	}
	var ups []struct {
		Message *wrap `json:"message"`
		Member  *wrap `json:"my_chat_member"`
		Post    *wrap `json:"channel_post"`
	}
	in := map[string]any{"limit": 100, "timeout": 0, "allowed_updates": []string{"message", "my_chat_member", "channel_post"}}
	if err := x.tgCall(token, "getUpdates", in, &ups); err != nil {
		return nil, err
	}
	out, seen := []tgChat{}, map[int64]bool{}
	for i := len(ups) - 1; i >= 0; i-- {
		for _, w := range []*wrap{ups[i].Message, ups[i].Member, ups[i].Post} {
			if w == nil || w.Chat.ID == 0 || seen[w.Chat.ID] {
				continue
			}
			c := chat{w.Chat.ID, w.Chat.Type, w.Chat.Title, w.Chat.Username, w.Chat.First, w.Chat.Last}
			seen[c.ID] = true
			name := c.Title
			if name == "" {
				name = strings.TrimSpace(c.First + " " + c.Last)
			}
			if name == "" {
				name = c.Username
			}
			out = append(out, tgChat{ID: strconv.FormatInt(c.ID, 10), Name: store.Clean(name, 80), Type: store.Clean(c.Type, 12)})
		}
	}
	return out, nil
}

// ---------- API (admin, human session, step-up for changes) ----------

func telegramView(a *core.App) map[string]any {
	t, x := loadTelegram(a), ns(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	return map[string]any{"enabled": t.Enabled, "token_set": t.Token != "", "bot": t.Bot, "chat": t.Chat, "chat_name": t.Name, "last": x.tgLast}
}

func TelegramSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	var in struct {
		Token   *string
		Chat    *string
		Name    string `json:"chat_name"`
		Enabled *bool
		Clear   bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Token == nil && in.Chat == nil && in.Enabled == nil && !in.Clear {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	if in.Token != nil && !tgTokenRE.MatchString(*in.Token) {
		core.WriteError(w, 400, "token bot tidak valid; salin seluruhnya dari BotFather, bentuknya angka:huruf")
		return
	}
	if in.Chat != nil && !tgChatRE.MatchString(*in.Chat) {
		core.WriteError(w, 400, "id chat tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	t, x := loadTelegram(a), ns(a)
	var ch []string
	var bad error
	set := func(k, v string) { bad = errors.Join(bad, a.Store.SetSetting(k, v)) }
	switch {
	case in.Clear:
		for _, k := range []string{kTgEnabled, kTgToken, kTgBot, kTgChat, kTgName} {
			set(k, "")
		}
		ch = append(ch, "telegram dihapus")
	case in.Token != nil:
		var me struct {
			Username string `json:"username"`
		}
		if err := x.tgCall(*in.Token, "getMe", map[string]any{}, &me); err != nil {
			core.WriteError(w, 400, err.Error())
			return
		}
		enc, err := crypto.Seal(a.Key, []byte(*in.Token))
		if err != nil {
			core.WriteError(w, 500, "gagal menyimpan")
			return
		}
		set(kTgToken, hex.EncodeToString(enc))
		set(kTgBot, store.Clean(me.Username, 40))
		if t.Token != *in.Token { // another bot does not know the chat of the old one
			set(kTgChat, "")
			set(kTgName, "")
			set(kTgEnabled, "")
			t.Chat = ""
		}
		ch = append(ch, "token telegram diganti")
	}
	if in.Chat != nil && !in.Clear {
		set(kTgChat, *in.Chat)
		set(kTgName, store.Clean(in.Name, 80))
		t.Chat = *in.Chat
		ch = append(ch, "chat telegram dipilih")
	}
	if in.Enabled != nil && !in.Clear {
		if *in.Enabled && (loadTelegram(a).Token == "" || t.Chat == "") {
			core.WriteError(w, 400, "isi token bot dan pilih chat dulu")
			return
		}
		if *in.Enabled && !loadConfig(a).on() { // the first channel: existing alerts are recorded, not sent
			set(kState, "")
			x.mu.Lock()
			x.fresh = true
			x.mu.Unlock()
		}
		set(kTgEnabled, map[bool]string{true: "1"}[*in.Enabled])
		ch = append(ch, map[bool]string{true: "telegram aktif", false: "telegram nonaktif"}[*in.Enabled])
	}
	if bad != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "notify_config", strings.Join(ch, ", "), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, telegramView(a))
}

func TelegramChats(a *core.App, w http.ResponseWriter, _ *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	t := loadTelegram(a)
	if t.Token == "" {
		core.WriteError(w, 400, "isi token bot dan pilih chat dulu")
		return
	}
	l, err := ns(a).tgChats(t.Token)
	if err != nil {
		core.WriteError(w, 502, err.Error())
		return
	}
	core.WriteJSON(w, 200, map[string]any{"chats": l})
}

func TelegramTest(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	t, x := loadTelegram(a), ns(a)
	if t.Token == "" || t.Chat == "" {
		core.WriteError(w, 400, "isi token bot dan pilih chat dulu")
		return
	}
	if !x.rateOK(a.Now()) {
		core.WriteError(w, 429, "terlalu banyak pesan dalam satu jam")
		return
	}
	lang := loadConfig(a).Lang
	err := x.tgSend(a, t, mustText(lang, "push.test.t", nil), mustText(lang, "push.test.d", nil))
	x.recordTg(a.Now(), err, t.Token)
	x.count(a.Now())
	a.Store.Audit(ss.User, "notify_test", map[bool]string{true: "telegram ok", false: "telegram gagal"}[err == nil], a.ClientIP(r), a.Now())
	if err != nil {
		core.WriteJSON(w, 200, map[string]any{"ok": false, "error": scrub(err.Error(), t.Token)})
		return
	}
	core.WriteJSON(w, 200, map[string]any{"ok": true})
}
