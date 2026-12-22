package warp

import (
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/store"
)

// Panduan "VPS sendiri" (`lab egress vps ...`): prepare membuat kunci khusus, script menampilkan perintah untuk VPS, finish mencocokkan sidik jari
// lalu menyimpan dan menjalankan sumber, cancel membuang penyiapan. Panel tidak pernah menerima kunci privat.

// resultRE sama dengan RESULT_RE di cli/labcli/vpsscript.py (dijaga tes). Hanya bagian yang cocok yang diteruskan ke lab, bukan teks tempelan.
var resultRE = regexp.MustCompile(`MACPANEL-PROXY v1 user=macpanel-[a-z0-9]{1,20} port=(?:-|[0-9]{1,5}(?:,[0-9]{1,5}){0,7}) hostkey=SHA256:[A-Za-z0-9+/]{43}`)

// resultLine mengambil satu baris hasil dari teks tempelan; terminal sempit bisa memotongnya, jadi dicoba juga tanpa ganti baris.
func resultLine(text string) string {
	if len(text) > 8000 {
		return ""
	}
	if m := resultRE.FindString(strings.Join(strings.Fields(text), " ")); m != "" {
		return m
	}
	return resultRE.FindString(strings.NewReplacer("\r", "", "\n", "").Replace(text))
}

// VpsPrepare: langkah 1. Mengulang untuk nama yang sama hanya memperbaiki alamat atau port.
func VpsPrepare(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		ID      string `json:"id"`
		Host    string `json:"host"`
		SSHPort int    `json:"ssh_port"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.SSHPort == 0 {
		in.SSHPort = 22
	}
	if !SourceIDRE.MatchString(in.ID) || !hostRE.MatchString(in.Host) || !validPort(in.SSHPort) {
		core.WriteError(w, 400, "nama sumber, host, atau port SSH tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	res := a.Mutate([]string{"egress", "vps", "prepare", in.ID, "--host", in.Host, "--ssh-port", strconv.Itoa(in.SSHPort)}, "")
	a.Record(w, ss, a.ClientIP(r), "egress_vps_prepare", in.ID, res)
}

// VpsScript mengembalikan perintah penyiapan dan pembatalan (hanya berisi kunci publik).
func VpsScript(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id := r.PathValue("id")
	if !SourceIDRE.MatchString(id) {
		core.WriteError(w, 400, "penyiapan atau aksi tidak valid")
		return
	}
	lang := "id"
	if r.URL.Query().Get("lang") == "en" {
		lang = "en"
	}
	core.LabPublicJSON(a, w, []string{"egress", "vps", "script", id, "--json", "--lang", lang}, 30*time.Second, "gagal menyiapkan perintah untuk VPS")
}

// VpsFinish: langkah 3, dengan baris hasil dari VPS.
func VpsFinish(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Result string `json:"result"`
	}
	id := r.PathValue("id")
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !SourceIDRE.MatchString(id) {
		core.WriteError(w, 400, "penyiapan atau aksi tidak valid")
		return
	}
	line := resultLine(in.Result)
	if line == "" {
		core.WriteError(w, 400, "baris hasil tidak dikenali; salin baris yang diawali MACPANEL-PROXY dari terminal VPS")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"egress", "vps", "finish", id, line}, "", 120*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "egress_vps_finish", id, res)
}

// VpsCancel membuang penyiapan yang belum selesai berikut kunci khususnya.
func VpsCancel(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id := r.PathValue("id")
	if !SourceIDRE.MatchString(id) {
		core.WriteError(w, 400, "penyiapan atau aksi tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	res := a.Mutate([]string{"egress", "vps", "cancel", id}, "")
	a.Record(w, ss, a.ClientIP(r), "egress_vps_cancel", id, res)
}
