package core

import (
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"strconv"
	"strings"
	"time"
)

// writeGrace: the time to send one JSON answer, no matter how long the action behind it took.
const writeGrace = 30 * time.Second

func SecHeaders(w http.ResponseWriter) {
	h := w.Header()
	h.Set("Cache-Control", "no-store")
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("X-Frame-Options", "DENY")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
	h.Set("Cross-Origin-Opener-Policy", "same-origin")
}

func WriteJSON(w http.ResponseWriter, code int, v any) {
	// The WriteTimeout of the server counts from the moment the request was read. An action that takes longer (installing a package, waiting for a.Mu) finishes
	// correctly, but its answer is lost; set a new write deadline right before answering. An error = a writer without deadlines (tests), ignored.
	_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(writeGrace))
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}

// WriteError answers {"error": msg} plus "code"/"args" from the ErrTexts catalog so that the UI can translate it. A new literal message must be registered in
// errtexts.go (guarded by TestErrTextsCoverWriteError).
func WriteError(w http.ResponseWriter, code int, msg string) {
	WriteJSON(w, code, ErrBody(msg))
}

var errBadBody = errors.New("bad request")

func DecodeJSON(w http.ResponseWriter, r *http.Request, v any) bool {
	return DecodeJSONLimit(w, r, v, MaxBodySize)
}

// DecodeJSONLimit limits the body size per route; the config editor needs more than the default.
func DecodeJSONLimit(w http.ResponseWriter, r *http.Request, v any, limit int64) bool {
	r.Body = http.MaxBytesReader(w, r.Body, limit)
	d := json.NewDecoder(r.Body)
	d.DisallowUnknownFields()
	if err := d.Decode(v); err != nil {
		code := 400
		if strings.Contains(err.Error(), "too large") {
			code = 413
		}
		body := ErrBody(errBadBody.Error())
		body["detail"] = decodeDetail(err)
		WriteJSON(w, code, body)
		return false
	}
	return true
}

// decodeDetail says what is wrong in the request body. An API client has no other way to know which key has a typo; the value is not copied because it can
// contain a password.
func decodeDetail(err error) string {
	var te *json.UnmarshalTypeError
	var mb *http.MaxBytesError
	switch {
	case errors.As(err, &mb):
		return "body larger than " + strconv.FormatInt(mb.Limit, 10) + " bytes"
	case errors.As(err, &te) && te.Field != "":
		return "field " + strconv.Quote(te.Field) + " must be " + te.Type.String()
	case strings.HasPrefix(err.Error(), "json: unknown field "):
		return strings.TrimPrefix(err.Error(), "json: ")
	case errors.Is(err, io.EOF):
		return "empty body, send a JSON object"
	}
	return "not a valid JSON object"
}

func (a *App) ClientIP(r *http.Request) string {
	host, _, _ := net.SplitHostPort(r.RemoteAddr)
	if ip := net.ParseIP(host); ip != nil && ip.IsLoopback() {
		if xff := r.Header.Get("X-Forwarded-For"); xff != "" {
			p := strings.Split(xff, ",")
			last := strings.TrimSpace(p[len(p)-1]) // nginx appends the last value; the client can forge the earlier ones
			if net.ParseIP(last) != nil {
				return last
			}
		}
	}
	return host
}

func (a *App) originOK(r *http.Request) bool {
	if sf := r.Header.Get("Sec-Fetch-Site"); sf != "" && sf != "same-origin" && sf != "none" {
		return false
	}
	o := r.Header.Get("Origin")
	if o == "" {
		return true
	}
	allowed := a.Cfg.Origins
	if len(allowed) == 0 {
		allowed = []string{"https://" + r.Host, "http://" + r.Host}
	}
	for _, x := range allowed {
		if o == x {
			return true
		}
	}
	return false
}

func (a *App) SetCookie(w http.ResponseWriter, tok string, maxAge int) {
	http.SetCookie(w, &http.Cookie{Name: CookieName, Value: tok, Path: "/", MaxAge: maxAge, HttpOnly: true, Secure: true, SameSite: http.SameSiteStrictMode})
}

func TooMany(w http.ResponseWriter) {
	w.Header().Set("Retry-After", strconv.Itoa(int(LockWindow.Seconds())))
	WriteError(w, 429, "terlalu banyak percobaan, coba lagi nanti")
}
