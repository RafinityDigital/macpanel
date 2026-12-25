package backup

import (
	"net/http"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The age public key for the secrets archive in backups (site .env files, database passwords). The panel only knows the public key; a private key is never
// created, stored or logged here.

var (
	agePrivateRE = regexp.MustCompile(`(?i)age-secret-key-|private key`)
	agePublicRE  = regexp.MustCompile(`^age1[0-9a-z]+$`)
)

const bech32Letters = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"

var bech32Gen = [5]uint32{0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3}

// recipientProblem says why key is not an intact age public key, "" when it is. The reason never contains the key, since a private key may have been pasted
// by mistake. The same rule lives in cli/labcli/backupdest.py and ui/src/features/backup/ageKey.ts; all three share testdata/recipients.json.
func recipientProblem(key string) string {
	switch {
	case agePrivateRE.MatchString(key):
		return "itu kunci privat, jadi ditolak dan tidak disimpan. Tempel kunci publiknya, yang diawali age1"
	case !agePublicRE.MatchString(key):
		return "kunci publik age tidak dikenali. Kuncinya diawali age1 dan tidak memuat spasi"
	case !bech32OK(key):
		return "kunci publik age tidak utuh: ada huruf yang hilang atau berubah. Salin lagi seluruh kuncinya"
	}
	return ""
}

// bech32OK checks length and checksum: X25519 (32 bytes) or the post-quantum hybrid (1216 bytes, the age-keygen 1.4 default), plus a 6-letter checksum.
func bech32OK(key string) bool {
	hrp, letters := "age", 58
	if strings.HasPrefix(key, "age1pq1") {
		hrp, letters = "age1pq", 1952
	}
	data := key[len(hrp)+1:]
	if len(data) != letters {
		return false
	}
	chk := uint32(1)
	add := func(v uint32) {
		top := chk >> 25
		chk = (chk&0x1ffffff)<<5 ^ v
		for i, g := range bech32Gen {
			if top>>i&1 == 1 {
				chk ^= g
			}
		}
	}
	for _, c := range []byte(hrp) {
		add(uint32(c >> 5))
	}
	add(0)
	for _, c := range []byte(hrp) {
		add(uint32(c & 31))
	}
	for _, c := range []byte(data) {
		v := strings.IndexByte(bech32Letters, c)
		if v < 0 {
			return false
		}
		add(uint32(v))
	}
	return chk == 1
}

// SecretsGet reports which key is in use (shortened), whether it is intact, and whether the age program is installed. An empty key means no secrets in backups.
func SecretsGet(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	res := a.RunLab([]string{"backup", "dest", "status"}, "")
	var st struct {
		Age *struct {
			Key       string `json:"key"`
			OK        bool   `json:"ok"`
			Installed bool   `json:"installed"`
		} `json:"age"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &st) || st.Age == nil {
		core.WriteError(w, 502, "gagal membaca pengaturan rahasia backup")
		return
	}
	core.WriteJSON(w, 200, st.Age)
}

// SecretsSet replaces the public key; an empty recipient turns the secrets archive off. Existing backups are left alone.
func SecretsSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Recipient *string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Recipient == nil {
		core.WriteError(w, 400, "recipient wajib: kunci publik age, atau teks kosong untuk mematikan")
		return
	}
	key, detail := strings.TrimSpace(*in.Recipient), "-"
	action := "backup_secrets_off"
	if key != "" {
		if why := recipientProblem(key); why != "" {
			core.WriteError(w, 400, why)
			return
		}
		action = "backup_secrets_on"
		detail = key[:16] + "…" + key[len(key)-6:]
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), action, detail, a.Mutate([]string{"backup", "dest", "set", "--age-recipient", key}, ""))
}

// SecretsTool installs the age program through Homebrew (no sudo).
func SecretsTool(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "backup_secrets_tool", "age", []string{"backup", "dest", "install-age"}, ""))
}
