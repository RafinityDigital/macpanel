package core

import (
	"net/http"
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// PageParams reads ?limit=&cursor=&q= for lists that are paginated on the server. An invalid value is rejected (the error is written to w, ok=false) so that
// the client knows what is wrong, instead of the value being replaced silently.
func PageParams(w http.ResponseWriter, r *http.Request) (store.PageReq, bool) {
	var p store.PageReq
	q := r.URL.Query()
	if v := q.Get("limit"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 1 || n > store.MaxPageLimit {
			WriteError(w, 400, "limit harus 1-"+strconv.Itoa(store.MaxPageLimit))
			return p, false
		}
		p.Limit = n
	}
	if v := q.Get("cursor"); v != "" {
		n, err := strconv.ParseInt(v, 10, 64)
		if err != nil || n < 1 {
			WriteError(w, 400, "cursor tidak valid")
			return p, false
		}
		p.Cursor = n
	}
	p.Q = store.Clean(q.Get("q"), 100)
	return p, true
}
