package traffic

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"errors"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// How long the visits are kept, and deleting them. Three kinds: details with an address or a page, plain numbers without either, and the log files of nginx.
const (
	keyKeep     = "traffic.keep_days"
	keyRaw      = "traffic.raw_days"
	defaultKeep = 30
	defaultRaw  = 7
	numberDays  = 400
)

var (
	keepChoices = []int{7, 30, 90, 365}
	rawChoices  = []int{7, 14, 30}
)

func setting(s *store.Store, key string, choices []int, def int) int {
	n, err := strconv.Atoi(s.Setting(key, ""))
	if err != nil || !slices.Contains(choices, n) {
		return def
	}
	return n
}

func KeepDays(s *store.Store) int { return setting(s, keyKeep, keepChoices, defaultKeep) }
func rawDays(s *store.Store) int  { return setting(s, keyRaw, rawChoices, defaultRaw) }

// Tidy drops what is older than the settings allow.
func Tidy(a *core.App) {
	reading.Lock()
	defer reading.Unlock()
	now := a.Now()
	a.Store.PruneTraffic(dayOf(now.AddDate(0, 0, 1-KeepDays(a.Store))), now.AddDate(0, 0, -numberDays).Unix())
	old := min(dayOf(now.AddDate(0, 0, 1-KeepDays(a.Store))), now.Unix()-againDays*24*3600)
	a.Store.PruneGuard(old)
	guardOf(a).count.forgetUses(func(_ string, last int64) bool { return last < old })
	_ = collect(a) // what is dropped from the log below has been counted
	cut := now.AddDate(0, 0, -rawDays(a.Store)).Unix()
	for _, f := range rawFiles(a, "") {
		last := true // a line without a date goes with the one before it
		if err := rewrite(a, f, func(l []byte) bool {
			if t, ok := timeOf(l); ok {
				last = t >= cut
			}
			return last
		}); err != nil {
			log.Printf("log situs tidak bisa dipangkas: %v", err)
		}
	}
}

// rawFiles: the logs with the addresses of visitors and their rotated copies: the access logs of nginx, and what was found in forms. For one site: the logs that all
// sites share and its own.
func rawFiles(a *core.App, site string) []string {
	dir := filepath.Dir(a.LogDir)
	list := []string{LogFile(a), a.FormsLog(), filepath.Join(a.LogDir, site+".log")}
	if site == "" {
		own, _ := filepath.Glob(filepath.Join(a.LogDir, "*.log"))
		list = append([]string{LogFile(a), a.FormsLog(), filepath.Join(dir, "access.log")}, own...)
	}
	out := []string{}
	for _, f := range list {
		old, _ := filepath.Glob(f + ".*.gz")
		for _, x := range append([]string{f}, old...) {
			if fi, err := os.Lstat(x); err == nil && fi.Mode().IsRegular() {
				out = append(out, x)
			}
		}
	}
	return out
}

// timeOf reads the moment of a line, in our own format or in the common one of nginx.
func timeOf(l []byte) (int64, bool) {
	if s, ok := bytes.CutPrefix(l, []byte(`{"t":`)); ok {
		i := bytes.IndexAny(s, ".,")
		if i < 0 {
			return 0, false
		}
		n, err := strconv.ParseInt(string(s[:i]), 10, 64)
		return n, err == nil
	}
	_, s, ok := bytes.Cut(l, []byte(" ["))
	if !ok || len(s) < 26 {
		return 0, false
	}
	t, err := time.Parse("02/Jan/2006:15:04:05 -0700", string(s[:26]))
	return t.Unix(), err == nil
}

// siteOf: the site of a line in a log that all sites share: of its host name in the log of nginx, and as it is in the one of the forms.
func siteOf(l []byte) string {
	_, s, _ := bytes.Cut(l, []byte(`,"h":"`))
	if i := bytes.IndexAny(s, `."`); i >= 0 {
		s = s[:i]
	}
	return string(s)
}

// rewrite drops the lines that keep refuses. nginx goes on writing to the same file at its end, so the file is emptied and filled again instead of replaced.
// A rotated copy without a line left is deleted.
func rewrite(a *core.App, path string, keep func([]byte) bool) error {
	packed := strings.HasSuffix(path, ".gz")
	in, err := os.Open(path)
	if err != nil {
		return err
	}
	defer in.Close()
	fi, err := in.Stat()
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(path), ".macpanel-*")
	if err != nil {
		return err
	}
	defer func() { _ = tmp.Close(); _ = os.Remove(tmp.Name()) }()
	var src io.Reader = in
	var dst io.Writer = tmp
	var gz *gzip.Writer
	if packed {
		z, err := gzip.NewReader(in)
		if err != nil {
			return err
		}
		gz = gzip.NewWriter(tmp)
		src, dst = z, gz
	}
	r, kept, dropped := bufio.NewReaderSize(src, 1<<20), 0, 0
	read, _ := strconv.ParseInt(a.Store.Setting(posKey, "0"), 10, 64)
	var at, counted int64 // of what stays, collect has read the first `counted` bytes
	pass := func() error {
		for {
			l, err := r.ReadBytes('\n')
			if len(l) > 0 {
				if keep(l) {
					if _, err := dst.Write(l); err != nil {
						return err
					}
					kept++
					if at < read {
						counted += int64(len(l))
					}
				} else {
					dropped++
				}
				at += int64(len(l))
			}
			if errors.Is(err, io.EOF) {
				return nil
			}
			if err != nil {
				return err
			}
		}
	}
	if err := pass(); err != nil || dropped == 0 {
		return err
	}
	if packed {
		if kept == 0 {
			return os.Remove(path)
		}
		return errors.Join(gz.Close(), tmp.Chmod(fi.Mode().Perm()), os.Rename(tmp.Name(), path))
	}
	out, err := os.OpenFile(path, os.O_WRONLY|os.O_APPEND, 0)
	if err != nil {
		return err
	}
	defer out.Close()
	if err := pass(); err != nil { // what nginx wrote in the meantime
		return err
	}
	if err := out.Truncate(0); err != nil {
		return err
	}
	if _, err := tmp.Seek(0, io.SeekStart); err != nil {
		return err
	}
	if path != LogFile(a) {
		return copyLines(out, tmp)
	}
	if err := copyLines(out, io.LimitReader(tmp, counted)); err != nil {
		return err
	}
	if fi, err = out.Stat(); err != nil {
		return err
	}
	// What came after collect is still to be counted.
	return errors.Join(copyLines(out, tmp), a.Store.SetSetting(posKey, strconv.FormatInt(fi.Size(), 10)))
}

// copyLines writes whole lines in large pieces: nginx appends to the same file, and one of its lines must not end up inside another.
func copyLines(dst io.Writer, src io.Reader) error {
	r, buf := bufio.NewReaderSize(src, 1<<20), make([]byte, 0, chunk)
	for {
		l, err := r.ReadBytes('\n')
		buf = append(buf, l...)
		if err != nil && !errors.Is(err, io.EOF) {
			return err
		}
		if len(buf) >= chunk || err != nil {
			if _, werr := dst.Write(buf); werr != nil {
				return werr
			}
			buf = buf[:0]
		}
		if err != nil {
			return nil
		}
	}
}

// forget deletes the visits of a site from the numbers and from the log files; "" = of all sites.
func forget(a *core.App, site string) error {
	reading.Lock()
	defer reading.Unlock()
	_ = collect(a)
	errs := []error{}
	own := filepath.Join(a.LogDir, site+".log")
	for _, f := range rawFiles(a, site) {
		errs = append(errs, rewrite(a, f, func(l []byte) bool { return site != "" && !strings.HasPrefix(f, own) && siteOf(l) != site }))
	}
	guardOf(a).count.forget(site)
	guardOf(a).count.forgetUses(func(s string, _ int64) bool { return site == "" || s == site })
	return errors.Join(append(errs, a.Store.ForgetTraffic(site), a.Store.ForgetGuard(site, a.Now().Unix()))...)
}

type storage struct {
	Keep       int      `json:"keep"`
	KeepChoice []int    `json:"keep_choices"`
	Raw        int      `json:"raw"`
	RawChoice  []int    `json:"raw_choices"`
	Numbers    int      `json:"numbers"`
	Rows       int64    `json:"rows"`
	RawBytes   int64    `json:"raw_bytes"`
	Oldest     int64    `json:"oldest"`
	Sites      []string `json:"sites"` // with something to delete
}

func storageOf(a *core.App) (storage, error) {
	d, q := storage{Keep: KeepDays(a.Store), KeepChoice: keepChoices, Raw: rawDays(a.Store), RawChoice: rawChoices, Numbers: numberDays, Sites: []string{}}, &reader{s: a.Store}
	q.one(&d.Rows, "SELECT (SELECT COUNT(*) FROM traffic_ip)+(SELECT COUNT(*) FROM traffic_page)+(SELECT COUNT(*) FROM waf_hit)+(SELECT COUNT(*) FROM traffic)+(SELECT COUNT(*) FROM traffic_dim)+(SELECT COUNT(*) FROM waf_num)+(SELECT COUNT(*) FROM waf_held)")
	q.one(&d.Oldest, "SELECT COALESCE(MIN(t),0) FROM traffic")
	q.rows(func(scan func(...any) error) error {
		var s string
		if err := scan(&s); err != nil {
			return err
		}
		d.Sites = append(d.Sites, s)
		return nil
	}, "SELECT site FROM traffic UNION SELECT site FROM waf_num UNION SELECT site FROM waf_held ORDER BY site")
	for _, f := range rawFiles(a, "") {
		if fi, err := os.Stat(f); err == nil {
			d.RawBytes += fi.Size()
		}
	}
	return d, q.err
}

func Storage(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	d, err := storageOf(a)
	if err != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	core.WriteJSON(w, 200, d)
}

// SetStorage changes how long visits are kept. A shorter time deletes at once.
func SetStorage(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Keep, Raw int }
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !slices.Contains(keepChoices, in.Keep) || !slices.Contains(rawChoices, in.Raw) {
		core.WriteError(w, 400, "masa simpan kunjungan tidak ada di pilihan")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	was := strconv.Itoa(KeepDays(a.Store)) + "/" + strconv.Itoa(rawDays(a.Store))
	if errors.Join(a.Store.SetSetting(keyKeep, strconv.Itoa(in.Keep)), a.Store.SetSetting(keyRaw, strconv.Itoa(in.Raw))) != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "traffic_keep", was+" -> "+strconv.Itoa(in.Keep)+"/"+strconv.Itoa(in.Raw)+" hari", a.ClientIP(r), a.Now())
	Tidy(a)
	Storage(a, w, r, ss)
}

// Clear deletes the visits of one site or of all sites.
func Clear(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Site string
		All  bool
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.All == (in.Site != "") || in.Site != "" && !core.SiteRE.MatchString(in.Site) {
		core.WriteError(w, 400, "pilih satu situs atau semua situs")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	what := in.Site
	if in.All {
		what = "*"
	}
	err := forget(a, in.Site)
	a.Store.Audit(ss.User, "traffic_clear", what, a.ClientIP(r), a.Now())
	if err != nil {
		log.Printf("statistik tidak terhapus seluruhnya: %v", err)
		core.WriteError(w, 500, "sebagian catatan kunjungan tidak bisa dihapus")
		return
	}
	Storage(a, w, r, ss)
}
