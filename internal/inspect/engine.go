package inspect

import (
	"bytes"
	"embed"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"regexp"
	"runtime/debug"
	"slices"
	"strconv"
	"strings"

	"github.com/corazawaf/coraza/v3"
	"github.com/corazawaf/coraza/v3/experimental/plugins/plugintypes"
	"github.com/corazawaf/coraza/v3/types"
	"github.com/corazawaf/coraza/v3/types/variables"
)

// crs holds the rules of others, unchanged (scripts/crs.sh); rules holds what MacPanel sets around them.
//
//go:embed crs rules
var files embed.FS

const (
	// MaxBody is how much of a body is looked at, in bytes. The settings may ask for less. rules/before.conf has the same number, plus one.
	MaxBody = 128 << 10
	// threshold is the score from which a request is refused: one hit of a rule that is called critical.
	threshold = 5
	maxNames  = 5
	maxHits   = 20
)

// profiles: what is loaded besides the rules that every site gets.
var profiles = map[string][]string{"common": nil, "wordpress": {"Include crs/wordpress/wordpress-rule-exclusions-before.conf"}}

// loggedOnly are rules that never add to the score (rules/after.conf).
var loggedOnly = map[int]bool{920120: true}

// points is the score of a severity, as CRS sets it in REQUEST-901-INITIALIZATION.conf.
var points = map[types.RuleSeverity]int{types.RuleSeverityCritical: 5, types.RuleSeverityError: 4, types.RuleSeverityWarning: 3, types.RuleSeverityNotice: 2}

// transaction is what the engine can do beyond its public interface. Exceptions are handed over by these calls, so nothing from the settings is ever put into the
// text of a rule. newEngine refuses to start with a version of Coraza that does not have them.
type transaction interface {
	types.Transaction
	Variables() plugintypes.TransactionVariables
	RemoveRuleByID(id int)
	RemoveRuleTargetByID(id int, variable variables.RuleVariable, key string, keyRx *regexp.Regexp)
}

// engine is one set of loaded rules. It may be used by several requests at once.
type engine struct{ waf coraza.WAF }

// newEngine loads the rules of a profile, which takes about a tenth of a second. more: extra rules, for tests only.
func newEngine(profile string, more ...string) (*engine, error) {
	own, ok := profiles[profile]
	if !ok {
		return nil, fmt.Errorf("unknown profile %q", profile)
	}
	addActions()
	c := coraza.NewWAFConfig().WithRootFS(files)
	for _, d := range slices.Concat(
		[]string{"Include rules/before.conf", "Include crs/crs-setup.conf.example"}, own,
		[]string{"Include crs/rules/REQUEST-901-*.conf", "Include rules/malformed.conf", "Include crs/rules/REQUEST-90[2-9]-*.conf"}, more,
		[]string{"Include crs/rules/REQUEST-9[1-9]*.conf", "Include rules/after.conf"},
	) {
		c = c.WithDirectives(d)
	}
	w, err := coraza.NewWAF(c)
	if err != nil {
		return nil, err
	}
	tx := w.NewTransaction()
	defer func() { _ = tx.Close() }()
	if _, ok := tx.(transaction); !ok {
		return nil, errors.New("this version of Coraza cannot make exceptions for a page")
	}
	return &engine{w}, nil
}

// close gives back the memory of the rules. Requests that are still being looked at are not affected.
func (e *engine) close() {
	if c, ok := e.waf.(io.Closer); ok {
		_ = c.Close()
	}
}

// hit is one rule that matched, without anything that the visitor sent: only names, and only those that look like one.
type hit struct {
	ID     int      `json:"id"`
	Kind   string   `json:"k"`
	Fields []string `json:"f"`
	Score  int      `json:"s"`
	Long   bool     `json:"l"`
}

// longText: a value with more bytes than this is called long in the log, which does not say how long. What tools for attacks send is short (nine out of ten
// requests in the tests of CRS stay below 65), and people who write articles with code in them do not. The panel does not count what was found in a long one.
const longText = 100

type verdict struct {
	score   int
	hits    []hit
	tooMany bool // more fields than are looked at; nothing else is known then
}

func (v verdict) refuse() bool { return v.score >= threshold }

// inspect runs the rules over one request. body is nil when it must not be looked at; the address and the headers always are.
func (e *engine) inspect(r *http.Request, visitor string, body []byte, allowed []exception) (verdict, error) {
	tx := e.waf.NewTransaction().(transaction)
	defer func() { _ = tx.Close() }()
	for _, x := range allowed {
		x.apply(tx)
	}
	tx.ProcessConnection(visitor, 0, "", 0)
	tx.ProcessURI(r.RequestURI, r.Method, r.Proto)
	tx.SetServerName(r.Host)
	tx.AddRequestHeader("Host", r.Host)
	for k, vs := range r.Header {
		if strings.HasPrefix(k, "X-Mp-") {
			continue
		}
		for _, v := range vs {
			tx.AddRequestHeader(k, v)
		}
	}
	for _, v := range r.TransferEncoding { // Go takes it out of the headers
		tx.AddRequestHeader("Transfer-Encoding", v)
	}
	tx.ProcessRequestHeaders()
	if len(body) > 0 {
		if tx.Variables().RequestBodyProcessor().Get() == "XML" {
			body = readable(body)
		}
		if _, _, err := tx.WriteRequestBody(body); err != nil {
			return verdict{}, err
		}
	}
	if _, err := tx.ProcessRequestBody(); err != nil {
		return verdict{}, err
	}
	if tx.IsRuleEngineOff() { // rules 90010 and 90011
		return verdict{tooMany: true}, nil
	}
	return e.read(tx)
}

func (e *engine) read(tx transaction) (verdict, error) {
	var v verdict
	for _, m := range tx.MatchedRules() {
		// CRS calculates with rules too. Only those that mean something about the request have a severity.
		if id, severity := m.Rule().ID(), m.Rule().Severity(); severity != types.RuleSeverityUnset && len(v.hits) < maxHits {
			s := points[severity]
			if loggedOnly[id] {
				s = 0
			}
			v.hits = append(v.hits, hit{id, kind(id, m.Rule().Tags()), names(tx, m), s, inLongText(m)})
		}
	}
	sum := tx.Variables().TX().Get("blocking_inbound_anomaly_score")
	if len(sum) != 1 {
		return v, errors.New("the rules did not come to a score")
	}
	var err error
	v.score, err = strconv.Atoi(sum[0])
	return v, err
}

var (
	uploadRules = map[int]bool{200003: true, 200007: true, 200016: true, 920120: true, 932180: true, 933110: true, 944140: true}
	kinds       = map[int]string{911: "protocol", 913: "scanner", 920: "protocol", 921: "protocol", 922: "upload", 930: "lfi", 931: "rfi", 932: "rce", 933: "php", 941: "xss", 942: "sqli", 943: "session", 944: "java"}
)

// kind puts a rule into one of the fixed groups that the interface has a text for.
func kind(id int, tags []string) string {
	switch k := kinds[id/1000]; {
	case uploadRules[id]:
		return "upload"
	case k != "":
		return k
	case id/1000 == 200:
		return "protocol"
	case slices.Contains(tags, "attack-rce"): // 934: code for Node.js and Ruby, next to addresses inside the network
		return "rce"
	}
	return "other"
}

// named are the parts of a request that have a name which can be told, and that an exception for one field is about.
var named = []variables.RuleVariable{
	variables.Args, variables.ArgsNames, variables.ArgsGet, variables.ArgsGetNames, variables.ArgsPost, variables.ArgsPostNames,
	variables.RequestCookies, variables.RequestCookiesNames, variables.RequestHeaders, variables.RequestHeadersNames,
	variables.Files, variables.FilesNames, variables.MultipartPartHeaders,
}

var nameRE = regexp.MustCompile(`^[A-Za-z0-9_.\-\[\]]{1,60}$`)

// header920450 is where rule 920450 keeps the headers it objects to. What it matched first is every header there is.
const header920450 = "header_name_920450_"

// names are the fields that a rule matched, at most maxNames. "?" stands for every name that is not certain to be one: a visitor can also send his password as a name.
func names(tx transaction, m types.MatchedRule) []string {
	out := []string{}
	for _, d := range m.MatchedDatas() {
		var name string
		if m.Rule().ID() == 920450 {
			k := strings.ToLower(d.Key())
			if d.Variable() != variables.TX || !strings.HasPrefix(k, header920450) {
				continue
			}
			name = k[len(header920450):]
		} else if slices.Contains(named, d.Variable()) {
			name = d.Key()
		} else {
			continue
		}
		if !nameRE.MatchString(name) || isKey(name) || !isName(tx, d.Variable(), name) {
			name = "?"
		}
		if !slices.Contains(out, name) {
			if out = append(out, name); len(out) == maxNames {
				break
			}
		}
	}
	slices.Sort(out) // they come in the order they were sent
	return out
}

func inLongText(m types.MatchedRule) bool {
	return slices.ContainsFunc(m.MatchedDatas(), func(d types.MatchData) bool {
		return slices.Contains(named, d.Variable()) && len(d.Value()) > longText
	})
}

// isName: whether a name was followed by a value. "?a1b2c3" and a line of plain text come out as a name without one, and are something that was sent.
func isName(tx transaction, v variables.RuleVariable, name string) bool {
	var values []string
	switch v {
	case variables.RequestHeaders, variables.RequestHeadersNames, variables.TX, variables.Files, variables.FilesNames, variables.MultipartPartHeaders:
		return true
	case variables.RequestCookies, variables.RequestCookiesNames:
		values = tx.Variables().RequestCookies().Get(name)
	default: // an argument. The engine does not always tell whether it was in the address or in the body
		values = tx.Variables().ArgsGet().Get(name)
		if p := tx.Variables().RequestHeaders().Get("content-type"); len(p) > 0 && formRE.MatchString(p[0]) {
			values = slices.Concat(values, tx.Variables().ArgsPost().Get(name))
		}
	}
	return slices.ContainsFunc(values, func(s string) bool { return s != "" })
}

// formRE: bodies that have names by their nature.
var formRE = regexp.MustCompile(`(?i)^\s*(?:application/(?:x-www-form-urlencoded|json|[^\s;,]*\+json)|multipart/)`)

// versions are those of Coraza and of CRS, for the status.
func versions() (engine, crs string) {
	if b, ok := debug.ReadBuildInfo(); ok {
		for _, d := range b.Deps {
			if d.Path == "github.com/corazawaf/coraza/v3" {
				engine = strings.TrimPrefix(d.Version, "v")
			}
		}
	}
	b, _ := fs.ReadFile(files, "crs/SOURCE")
	for line := range bytes.Lines(b) {
		if f := strings.Fields(string(line)); len(f) > 1 && f[0] == "crs" {
			crs = f[1]
		}
	}
	return engine, crs
}
