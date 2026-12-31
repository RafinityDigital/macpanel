package traffic_test

import (
	"encoding/json"
	"fmt"
	"io"
	"net/netip"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A stand-in for `macpanel waf` and `macpanel public emergency` that keeps the same file and refuses for the same reasons (cli/labcli/waf.py). This test binary
// plays it when it is started as the CLI.

func TestMain(m *testing.M) {
	if os.Getenv("MACPANEL_FAKE_CLI") == "1" {
		os.Exit(fakeCLI(os.Args[1:]))
	}
	os.Exit(m.Run())
}

type fakeEntry struct {
	IP  string `json:"ip"`
	Act string `json:"act"`
}

type fakeFile struct {
	IPs  []fakeEntry `json:"ips"`
	Auto struct {
		On    bool       `json:"on"`
		Limit int        `json:"limit"`
		Bans  []core.Ban `json:"bans"`
		Home  *core.Home `json:"home,omitempty"` // not in the file of an older version
	} `json:"auto"`
	Urgent core.Urgent `json:"urgent"`
}

func fakeCLI(args []string) int {
	root := os.Getenv("MACPANEL_HOME")
	path := filepath.Join(root, "nginx/guard/guard.json")
	in, _ := io.ReadAll(os.Stdin)
	if f, err := os.OpenFile(filepath.Join(root, "calls.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600); err == nil {
		fmt.Fprintf(f, "%s %s\n", strings.Join(args, " "), in)
		f.Close()
	}
	text := func(name string) string { b, _ := os.ReadFile(filepath.Join(root, name)); return string(b) }
	refuse := func(why string) int { fmt.Fprintln(os.Stderr, "macpanel: "+why); return 1 }
	now, _ := strconv.ParseInt(text("now"), 10, 64)
	var g fakeFile
	raw, err := os.ReadFile(path)
	if err == nil {
		err = json.Unmarshal(raw, &g)
	}
	cmd := strings.Join(args[:min(len(args), 3)], " ")
	if cmd == "waf status --json" {
		fmt.Println(`{"on":true,"rates":[],"sites":[],"ips":[],"blocks":[]}`)
		return 0
	}
	if strings.HasPrefix(cmd, "waf body ") { // the files body-status and body-found hold the answers
		if args[2] == "allow" {
			fmt.Println("OK: diizinkan")
			return 0
		}
		out := text("body-" + args[2])
		if i := slices.Index(args, "--limit"); i > 0 { // the newest ones, as the real one does
			var d struct {
				Rows []json.RawMessage `json:"rows"`
				More bool              `json:"more"`
			}
			n, _ := strconv.Atoi(args[i+1])
			if json.Unmarshal([]byte(out), &d) == nil && len(d.Rows) > n {
				d.Rows, d.More = d.Rows[:n], true
				b, _ := json.Marshal(d)
				out = string(b)
			}
		}
		fmt.Println(out)
		return 0
	}
	if why := text("fail"); why != "" { // nginx says no: everything stays as it was
		return refuse(why)
	}
	if err != nil {
		return refuse("pengaturan WAF rusak, jadi blokir otomatis menunggu. Simpan satu pengaturan WAF untuk memperbaikinya")
	}
	banned := func(ip string) int { return slices.IndexFunc(g.Auto.Bans, func(b core.Ban) bool { return b.IP == ip }) }
	listed := func(ip, act string) bool { return slices.Contains(g.IPs, fakeEntry{ip, act}) }
	look := func() { // the file "home" holds what Cloudflare says: an address, or why there is none
		h, said := core.Home{On: true, At: now}, text("home")
		if _, err := netip.ParseAddr(said); err == nil {
			h.IP = said
			g.Auto.Bans = slices.DeleteFunc(g.Auto.Bans, func(b core.Ban) bool { return b.IP == said })
		} else {
			h.Why = said
		}
		g.Auto.Home = &h
	}
	out := ""
	switch {
	case cmd == "waf auto set":
		for i, x := range args {
			switch x {
			case "--on":
				g.Auto.On = true
			case "--off":
				g.Auto.On, g.Auto.Bans = false, nil
			case "--limit":
				g.Auto.Limit, _ = strconv.Atoi(args[i+1])
			case "--home":
				g.Auto.Home = &core.Home{On: args[i+1] == "on"}
			}
		}
		out = "OK: diatur"
	case cmd == "waf auto tidy":
		g.Auto.Bans = slices.DeleteFunc(g.Auto.Bans, func(b core.Ban) bool { return b.Until <= now })
	case cmd == "waf auto look":
		look()
	case cmd == "waf auto ban":
		if text("home") != "" && (g.Auto.Home == nil || g.Auto.Home.On && now-g.Auto.Home.At >= 600) {
			look()
		}
		var list []struct {
			IP, Why string
			Minutes int64
			Again   bool
			Sites   []string
		}
		if json.Unmarshal(in, &list) != nil {
			return refuse("daftar blokir otomatis di stdin tidak valid (butir 1)")
		}
		g.Auto.Bans = slices.DeleteFunc(g.Auto.Bans, func(b core.Ban) bool { return b.Until <= now })
		added, skipped := []core.Ban{}, []map[string]string{}
		for i, x := range list {
			ip := core.BanKey(x.IP)
			if ip == "" || x.Minutes < 1 || x.Minutes > 1440 {
				return refuse(fmt.Sprintf("daftar blokir otomatis di stdin tidak valid (butir %d)", i+1))
			}
			first, _, _ := strings.Cut(ip, "/")
			why := ""
			switch addr := netip.MustParseAddr(first); {
			case !g.Auto.On:
				why = "off"
			case !core.Outside(addr):
				why = "own"
			case g.Auto.Home != nil && g.Auto.Home.IP == ip:
				why = "home"
			case listed(ip, "allow"):
				why = "allowed"
			case listed(ip, "deny"):
				why = "listed"
			case text("full") != "":
				why = "full"
			}
			if why != "" {
				skipped = append(skipped, map[string]string{"ip": ip, "why": why})
				continue
			}
			b := core.Ban{IP: ip, At: now, Until: now + x.Minutes*60, Again: x.Again, Why: x.Why, Sites: x.Sites}
			if n := banned(ip); n >= 0 {
				g.Auto.Bans[n] = b
			} else {
				g.Auto.Bans = append(g.Auto.Bans, b)
			}
			added = append(added, b)
		}
		b, _ := json.Marshal(map[string]any{"added": added, "skipped": skipped})
		out = string(b)
	case cmd == "waf auto release":
		n := banned(args[3])
		if n < 0 {
			return refuse(args[3] + " tidak sedang terblokir otomatis")
		}
		g.Auto.Bans = slices.Delete(g.Auto.Bans, n, n+1)
	case cmd == "waf ip allow", cmd == "waf ip block":
		if n := banned(args[3]); n >= 0 {
			g.Auto.Bans = slices.Delete(g.Auto.Bans, n, n+1)
		}
		g.IPs = append(g.IPs, fakeEntry{args[3], map[string]string{"allow": "allow", "block": "deny"}[args[2]]})
	case strings.HasPrefix(cmd, "public emergency "):
		g.Urgent = core.Urgent{Level: strings.TrimPrefix(args[2], "off"), At: now}
	default:
		return refuse("tidak dikenal: " + cmd)
	}
	b, _ := json.Marshal(g)
	if err := os.WriteFile(path+".tmp", b, 0o600); err != nil || os.Rename(path+".tmp", path) != nil {
		return refuse("tidak tersimpan")
	}
	if text("mute") != "" { // the change is made, but its answer is lost
		return 1
	}
	fmt.Println(out)
	return 0
}

// guardEnv is a panel whose log and CLI are played by the test.
type guardEnv struct {
	t *testing.T
	*core.App
	post func(path, body string) (int, string)
	get  func(path string) (int, string)
	move func(seconds int)
	put  func(name, text string)
	raw  func(string)
}

func newGuard(t *testing.T) *guardEnv {
	t.Helper()
	o := testenv.NewOpsEnv(t, "")
	me, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	o.SetLab("GORACE=atexit_sleep_ms=0 MACPANEL_FAKE_CLI=1 exec '" + me + "' \"$@\"\n")
	o.Stepup()
	e := &guardEnv{t: t, App: o.App, post: o.Post, get: o.GetJSON}
	e.put = func(name, text string) {
		t.Helper()
		p := filepath.Join(o.App.Root, name)
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte(text), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	e.move = func(seconds int) {
		o.SetNow(o.Now().Add(secs(seconds)))
		e.put("now", strconv.FormatInt(o.Now().Unix(), 10))
		if seconds > 600 {
			o.Cookie, o.Csrf, _ = o.Login(o.Code(0))
		}
		o.Stepup()
	}
	e.raw = func(s string) {
		f, err := os.OpenFile(o.App.SitesLog(), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
		if err != nil {
			t.Fatal(err)
		}
		defer f.Close()
		if _, err := f.WriteString(s); err != nil {
			t.Fatal(err)
		}
	}
	e.put("sites/toko.conf", "server {}")
	e.put("nginx/guard/guard.json", `{"auto":{"on":true,"limit":20,"bans":[]},"urgent":{"level":"","at":0}}`)
	e.move(0)
	return e
}
