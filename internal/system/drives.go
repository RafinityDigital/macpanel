package system

import (
	"encoding/json"
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// driveIDRE: only diskutil identifiers (disk5, disk5s1). What it belongs to (must be a volume of a physical external disk, not of the internal disk) is checked
// by the CLI against `diskutil list external physical`, read at that moment.
var driveIDRE = regexp.MustCompile(`^disk[0-9]{1,4}(s[0-9]{1,4})?$`)

// ValidDriveID is also used by tests.
func ValidDriveID(id string) bool { return driveIDRE.MatchString(id) }

// SysDrives: GET /api/sys/drives. The connected physical external disks with their volumes, mounted or not. Read-only.
func SysDrives(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "drive", "list"}, 60*time.Second, "gagal membaca disk eksternal")
}

// SysDriveCheck: GET /api/sys/drive/check?id=disk5s1[&eject=1]. Whether the volume (or its whole physical disk) is safe to unmount: Docker, a running backup,
// open files. Read-only; the Unmount dialog shows it before the user presses the button.
func SysDriveCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id := r.URL.Query().Get("id")
	if !ValidDriveID(id) {
		core.WriteError(w, 400, "pengenal disk tidak valid")
		return
	}
	args := []string{"sys", "drive", "check", id}
	if r.URL.Query().Get("eject") == "1" {
		args = append(args, "--eject")
	}
	res := a.RunLabTimeout(args, "", 45*time.Second)
	var raw map[string]any
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &raw) {
		core.WriteError(w, 400, labMessage(res.Out, "gagal memeriksa pemakaian disk"))
		return
	}
	core.WriteJSON(w, 200, raw)
}

// labMessage: the last error line from lab (without the "lab: " prefix), masked and limited in length.
func labMessage(out, fallback string) string {
	lines := strings.Split(strings.TrimSpace(core.Scrub(out)), "\n")
	msg := strings.TrimPrefix(strings.TrimSpace(lines[len(lines)-1]), "lab: ")
	if msg == "" {
		return fallback
	}
	if len(msg) > 400 {
		msg = msg[:400]
	}
	return msg
}

// SysDriveAct: POST /api/sys/drive {action: mount|unmount|eject, id, force, confirm}. Runs as a job (diskutil can wait for more than ten seconds) and is
// audited. Unmount/eject needs the password again; force also needs confirm "paksa". The CLI repeats the safety checks (Docker, backup, open files) right
// before diskutil, so the check in the dialog is not the only guard.
func SysDriveAct(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Action  string
		ID      string
		Force   bool
		Confirm string
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	switch in.Action {
	case "mount", "unmount", "eject":
	default:
		core.WriteError(w, 400, "aksi harus mount, unmount, atau eject")
		return
	}
	if !ValidDriveID(in.ID) {
		core.WriteError(w, 400, "pengenal disk tidak valid")
		return
	}
	args := []string{"sys", "drive", in.Action, in.ID}
	if in.Action != "mount" {
		if in.Force {
			if in.Confirm != "paksa" {
				core.WriteError(w, 400, "ketik paksa untuk melepas disk yang masih dipakai")
				return
			}
			args = append(args, "--force")
		}
		if !a.RequireStepUp(w, ss) {
			return
		}
	} else if in.Force {
		core.WriteError(w, 400, "paksa hanya untuk melepas")
		return
	}
	detail := in.ID
	if in.Force {
		detail += " (paksa)"
	}
	before := mountedNow(a)
	// When it is done, drop the cached disk list so that the card, Overview and Monitor see the change right away.
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "drive_"+in.Action, detail, args, "", func() {
		forgetVolumes(a)
		if in.Action != "mount" {
			markReleased(a, before)
		}
	}))
}

const kReleased = "vol_released"

// ReleasedVolumes: the mount points that were unmounted or ejected from the panel, and when, so that they are not taken for a disk that dropped out by itself.
func ReleasedVolumes(a *core.App) map[string]int64 {
	m := map[string]int64{}
	_ = json.Unmarshal([]byte(a.Store.Setting(kReleased, "")), &m)
	return m
}

func mountedNow(a *core.App) []string {
	vols := core.Local[volHolder](a, "volumes").c.peek()
	if vols == nil { // never read since the panel started
		vols = volumesInfo(a)
	}
	out := []string{}
	for _, v := range vols {
		out = append(out, v.Mount)
	}
	return out
}

// markReleased records the volumes that are really gone after the action; a failed action records nothing.
func markReleased(a *core.App, before []string) {
	still := map[string]bool{}
	for _, v := range volumesInfo(a) {
		still[v.Mount] = true
	}
	now, m := a.Now().Unix(), ReleasedVolumes(a)
	for k, t := range m {
		if now-t > 86400 {
			delete(m, k)
		}
	}
	for _, mount := range before {
		if !still[mount] {
			m[mount] = now
		}
	}
	if b, err := json.Marshal(m); err == nil {
		_ = a.Store.SetSetting(kReleased, string(b))
	}
}
