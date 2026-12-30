package tasks

import (
	"encoding/json"
	"errors"
	"net/http"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type TaskRow struct {
	Name     string `json:"name"`
	Status   string `json:"status"`
	PID      string `json:"pid"`
	Exit     string `json:"exit"`
	Schedule string `json:"schedule"`
	Cmd      string `json:"cmd"`
	OldName  []int  `json:"old_name,omitempty"` // the lines of its script that still call `lab`, the name of macpanel that ended in 1.13.0; [0] = its command does
}

// oldName comes after the command of such a task (row in cli/labcli/worker.py): "perintahnya" or "baris 3, 7".
const oldName = "\tGAGAL, masih memanggil lab: "

func oldLines(s string) []int {
	if s == "perintahnya" {
		return []int{0}
	}
	var out []int
	for _, n := range strings.Split(strings.TrimPrefix(s, "baris "), ", ") {
		if i, err := strconv.Atoi(n); err == nil {
			out = append(out, i)
		}
	}
	return out
}

func ParseTasks(out string) []TaskRow {
	res := []TaskRow{}
	for _, l := range strings.Split(out, "\n") {
		head, cmd, _ := strings.Cut(l, "\t") // schedule and command are separated by a tab; the old format without a tab can still be read
		cmd, old, _ := strings.Cut(cmd, oldName)
		f := strings.Fields(head)
		if len(f) < 4 || f[0] == "NAMA" {
			continue
		}
		name, status, rest := f[0], f[1], f[2:]
		if status == "tidak" && len(rest) > 0 && rest[0] == "dimuat" {
			status, rest = "tidak dimuat", rest[1:]
		}
		if len(rest) < 2 {
			continue
		}
		res = append(res, TaskRow{Name: name, Status: status, PID: rest[0], Exit: rest[1], Schedule: strings.Join(rest[2:], " "), Cmd: strings.TrimSpace(cmd), OldName: oldLines(old)})
	}
	return res
}

var taskNameRE = regexp.MustCompile(`^[a-z][a-z0-9-]{0,39}$`)

var cmdCharsRE = regexp.MustCompile(`^[A-Za-z0-9_./:=@%+,~ -]{1,300}$`)

var everyRE = regexp.MustCompile(`^[0-9]{1,3}[mh]$`)

var atRE = regexp.MustCompile(`^([01][0-9]|2[0-3]):[0-5][0-9]$`)

var cmdPrograms = map[string]map[string]bool{ // allowed program -> allowed first subcommands (nil = anything)
	"php": nil, "node": nil, "python3": nil, "python": nil,
	"npm": {"run": true, "start": true}, "pnpm": {"run": true, "start": true}, "composer": {"run-script": true, "run": true},
}

var cmdBannedFlags = map[string]bool{
	"-r": true, "-R": true, "-B": true, "-E": true, "-F": true, "-f": true, "-d": true, "-S": true, "-a": true, "-i": true, // php
	"-e": true, "--eval": true, "-p": true, "--print": true, "--require": true, "-c": true, "--interactive": true, // node, python
}

// ValidCmd checks the command of a worker/cron job. A worker runs project code like Supervisor does; what is blocked is arbitrary code through flags (-r, -e,
// -c), unknown programs, paths outside ~/MacPanel/wwwroot, and debug ports.
func ValidCmd(a *core.App, cmd string) error {
	if !cmdCharsRE.MatchString(cmd) {
		return errors.New("perintah hanya boleh huruf, angka, dan _ . / : = @ % + , ~ - (tanpa kutip, $, ;, |, &)")
	}
	f := strings.Fields(cmd)
	if len(f) == 0 { // only spaces
		return errors.New("program harus salah satu: php, node, python3, python, npm, pnpm, composer")
	}
	allowed, ok := cmdPrograms[f[0]]
	if !ok {
		return errors.New("program harus salah satu: php, node, python3, python, npm, pnpm, composer")
	}
	if allowed != nil && (len(f) < 2 || !allowed[f[1]]) {
		return errors.New(f[0] + " hanya boleh dengan subperintah run/start")
	}
	for _, t := range f[1:] {
		switch {
		case cmdBannedFlags[t] || strings.HasPrefix(t, "--inspect") || t == "--eval" || strings.HasPrefix(t, "--eval="):
			return errors.New("flag " + t + " dilarang (kode sembarang atau port debug)")
		case strings.Contains(t, ".."):
			return errors.New("'..' dilarang")
		case strings.HasPrefix(t, "~"):
			return errors.New("~ tidak diperluas; pakai path absolut atau relatif")
		case strings.HasPrefix(t, "/"):
			if _, err := a.UnderDev(t); err != nil {
				return errors.New("path " + t + ": " + err.Error())
			}
		}
	}
	return nil
}

var taskTypes = map[string]bool{"cmd": true, "php": true, "node": true, "python": true, "shell": true, "url": true}

var typePrograms = map[string]map[string]bool{
	"php": {"php": true, "composer": true}, "node": {"node": true, "npm": true, "pnpm": true}, "python": {"python3": true, "python": true},
}

var urlRE = regexp.MustCompile(`^https?://[A-Za-z0-9._~:/?&=%+,@#-]{1,300}$`)

var cronRE = regexp.MustCompile(`^[0-9A-Za-z*/,@ -]{1,100}$`)

const maxScript = 20000

// ValidScript: a free shell script (behind the password prompt and recorded), limited only in size and NUL.
func ValidScript(s string) error {
	switch {
	case strings.TrimSpace(s) == "":
		return errors.New("skrip kosong")
	case len(s) > maxScript:
		return errors.New("skrip maksimal 20000 byte")
	case strings.ContainsRune(s, 0):
		return errors.New("skrip tidak boleh berisi karakter NUL")
	}
	return nil
}

func sortedKeys(m map[string]bool) []string {
	k := make([]string, 0, len(m))
	for x := range m {
		k = append(k, x)
	}
	sort.Strings(k)
	return k
}

func taskKind(w http.ResponseWriter, r *http.Request) (string, bool) {
	k := r.PathValue("kind")
	if k != "worker" && k != "job" {
		core.WriteError(w, 400, "jenis harus worker atau job")
		return "", false
	}
	return k, true
}

func TasksList(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	k, ok := taskKind(w, r)
	if !ok {
		return
	}
	res := a.RunLab([]string{k, "list"}, "")
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca daftar")
		return
	}
	core.WriteJSON(w, 200, map[string]any{"kind": k, "tasks": ParseTasks(res.Out)})
}

// taskInput: the fields of the Add and Edit forms. In an edit an empty field leaves that part of the task as it is.
type taskInput struct {
	Name, Dir, Cmd, PHP, Every, At, Cron, Type, Script, URL string
	Procs                                                   int
}

// args turns the form into options for lab. It answers 400 itself when something is not allowed.
func (in *taskInput) args(a *core.App, w http.ResponseWriter, k string, edit bool) (args []string, stdin string, ok bool) {
	if in.Type == "" && !edit {
		in.Type = "cmd"
	}
	switch {
	case in.Type != "" && !taskTypes[in.Type]:
		core.WriteError(w, 400, "type: cmd, php, node, python, shell, atau url")
		return
	case in.Type == "" && in.Cmd+in.Script+in.URL != "":
		core.WriteError(w, 400, "sebutkan type bila mengubah cmd, script, atau url")
		return
	case in.Type != "":
		args = append(args, "--type", in.Type)
	}
	if in.Dir != "" || !edit && in.Type != "url" {
		d, err := a.UnderDev(in.Dir)
		if err != nil {
			core.WriteError(w, 400, err.Error())
			return
		}
		if isDir, _ := core.StatDir(d); !isDir {
			core.WriteError(w, 400, "dir bukan folder")
			return
		}
		args = append(args, "--dir", d)
	}
	if in.Type != "shell" && in.Script != "" || in.Type != "url" && in.URL != "" || (in.Type == "shell" || in.Type == "url") && in.Cmd != "" {
		core.WriteError(w, 400, "script hanya untuk tipe shell, url hanya untuk tipe url, cmd tidak dipakai keduanya")
		return
	}
	switch {
	case edit && in.Cmd+in.Script+in.URL == "": // the content stays
	case in.Type == "shell":
		if err := ValidScript(in.Script); err != nil {
			core.WriteError(w, 400, err.Error())
			return
		}
		args = append(args, "--script-stdin")
		stdin = in.Script
	case in.Type == "url":
		if !urlRE.MatchString(in.URL) {
			core.WriteError(w, 400, "url harus http:// atau https:// tanpa spasi atau kutip, maks 300 karakter")
			return
		}
		args = append(args, "--url", in.URL)
	default:
		if err := ValidCmd(a, in.Cmd); err != nil {
			core.WriteError(w, 400, err.Error())
			return
		}
		if want := typePrograms[in.Type]; want != nil && !want[strings.Fields(in.Cmd)[0]] {
			core.WriteError(w, 400, "tipe "+in.Type+": program pertama harus "+strings.Join(sortedKeys(want), " atau "))
			return
		}
		args = append(args, "--cmd", in.Cmd)
	}
	if in.PHP != "" {
		if !core.ValidPHP(in.PHP) && (!edit || in.PHP != "auto") {
			core.WriteError(w, 400, "versi PHP tidak valid (8.2 atau lebih baru)")
			return
		}
		args = append(args, "--php", in.PHP)
	}
	if k == "worker" {
		if in.Every != "" || in.At != "" || in.Cron != "" {
			core.WriteError(w, 400, "worker tidak memakai jadwal")
			return
		}
		if in.Procs < 0 || in.Procs > 8 {
			core.WriteError(w, 400, "procs 1-8")
			return
		}
		if in.Procs > 1 || edit && in.Procs == 1 {
			args = append(args, "--procs", strconv.Itoa(in.Procs))
		}
		return args, stdin, true
	}
	if in.Procs != 0 {
		core.WriteError(w, 400, "job tidak memakai procs")
		return
	}
	n := 0
	for _, v := range []string{in.Every, in.At, in.Cron} {
		if v != "" {
			n++
		}
	}
	if n != 1 && (!edit || n != 0) {
		core.WriteError(w, 400, "isi tepat satu: every (mis. 5m), at (HH:MM), atau cron (5 kolom)")
		return
	}
	switch {
	case in.Cron != "":
		if !cronRE.MatchString(in.Cron) {
			core.WriteError(w, 400, "cron hanya boleh angka, huruf, * / , - dan spasi (maks 100 karakter)")
			return
		}
		args = append(args, "--cron", in.Cron)
	case in.Every != "":
		if !everyRE.MatchString(in.Every) || strings.HasPrefix(in.Every, "0") {
			core.WriteError(w, 400, "every: 1-999 diikuti m atau h")
			return
		}
		args = append(args, "--every", in.Every)
	case in.At != "":
		if !atRE.MatchString(in.At) {
			core.WriteError(w, 400, "at harus HH:MM")
			return
		}
		args = append(args, "--at", in.At)
	}
	return args, stdin, true
}

func TaskAdd(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	k, ok := taskKind(w, r)
	if !ok {
		return
	}
	var in taskInput
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !taskNameRE.MatchString(in.Name) {
		core.WriteError(w, 400, "nama: huruf kecil/angka/-, diawali huruf, maks 40")
		return
	}
	args, stdin, ok := in.args(a, w, k, false)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), k+"_add", in.Name, a.Mutate(append([]string{k, "add", in.Name}, args...), stdin))
}

// TaskGet: GET /api/tasks/{kind}/{name}, the content of a task for the Edit form. It is not masked, because the form saves it back, and a script can hold a password:
// so the same guards as for .env.
func TaskGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AppLogOK(w, ss) {
		return
	}
	k, n, ok := taskName(w, r)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	out, err := a.LabPlain([]string{k, "show", n}, 10*time.Second)
	var d map[string]any
	if err != nil || json.Unmarshal(out, &d) != nil {
		core.WriteError(w, 404, "tugas tidak ada atau tidak terbaca")
		return
	}
	a.Store.Audit(ss.User, "task_read", n, a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, d)
}

// TaskEdit: POST /api/tasks/{kind}/{name}/edit. Only the fields that are filled in change; lab puts the old task back when the new one cannot be loaded.
func TaskEdit(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	k, n, ok := taskName(w, r)
	if !ok {
		return
	}
	var in taskInput
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Name != "" && in.Name != n {
		core.WriteError(w, 400, "nama tugas tidak bisa diubah")
		return
	}
	args, stdin, ok := in.args(a, w, k, true)
	if !ok {
		return
	}
	if len(args) == 0 {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), k+"_edit", n, a.Mutate(append([]string{k, "edit", n}, args...), stdin))
}

func taskName(w http.ResponseWriter, r *http.Request) (string, string, bool) {
	k, ok := taskKind(w, r)
	if !ok {
		return "", "", false
	}
	n := r.PathValue("name")
	if !taskNameRE.MatchString(n) {
		core.WriteError(w, 400, "nama tidak valid")
		return "", "", false
	}
	return k, n, true
}

func TaskRestart(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	k, n, ok := taskName(w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), k+"_restart", n, a.Mutate([]string{k, "restart", n}, ""))
}

// TaskEnable turns on a worker/cron job that is stored as off: paused, or restored from a backup. Asks for the password again: from here on its command runs by
// itself.
func TaskEnable(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	k, n, ok := taskName(w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), k+"_enable", n, a.Mutate([]string{k, "enable", n}, ""))
}

// TaskDisable pauses a task: it stops and stays off, also after a restart of the Mac, until TaskEnable. Asks for the password again, like every stop.
func TaskDisable(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	k, n, ok := taskName(w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), k+"_disable", n, a.Mutate([]string{k, "disable", n}, ""))
}

func TaskRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	k, n, ok := taskName(w, r)
	if !ok {
		return
	}
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Confirm != n {
		core.WriteError(w, 400, "ketik ulang nama untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), k+"_remove", n, a.Mutate([]string{k, "remove", n}, ""))
}

func TaskLogs(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AppLogOK(w, ss) {
		return
	}
	k, n, ok := taskName(w, r)
	if !ok {
		return
	}
	lines := 40
	if q := r.URL.Query().Get("n"); q != "" {
		v, err := strconv.Atoi(q)
		if err != nil || !core.LogN.MatchString(q) || v < 1 || v > 500 {
			core.WriteError(w, 400, "n 1-500")
			return
		}
		lines = v
	}
	res := a.RunLab([]string{k, "logs", n, "-n", strconv.Itoa(lines)}, "")
	if res.Code != 0 {
		core.WriteError(w, 404, "log tidak tersedia")
		return
	}
	core.WriteJSON(w, 200, map[string]any{"name": n, "log": core.CleanLog(res.Out)})
}

// Laravel: the Laravel projects in nginx with suggestions for a scheduler cron / queue worker (read-only; created through POST /api/tasks/{kind}).
func Laravel(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"laravel", "detect"}, 30*time.Second, "gagal mendeteksi proyek Laravel")
}
