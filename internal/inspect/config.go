package inspect

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"regexp"
	"strings"

	"github.com/corazawaf/coraza/v3/types/variables"
)

const (
	maxConfig  = 8 << 20
	maxAllowed = 200
	allRules   = 0 // the body of the page is not looked at
)

// config is the file that `macpanel` writes. It is not trusted: one wrong value and the whole file is refused, so that a page is never open by a misunderstanding.
type config struct {
	V     int                  `json:"v"`
	Limit int64                `json:"limit"`
	Sites map[string]site      `json:"sites"`
	Pass  map[string]checkPage `json:"pass"` // not there in the settings of 1.16
}

type site struct {
	Profile string      `json:"profile"`
	Allow   []exception `json:"allow"`
}

// checkPage is a site that shows its check page (pass.go). Nobody else may see the key, so no message quotes it.
type checkPage struct {
	Key   string `json:"key"`
	Since int64  `json:"since"`
}

// exception is something the owner allowed: a rule that does not look at one field, or at anything, on one page. It has no text of a rule and never becomes one.
// A * in the name of a field stands for a number, as in json.rows.*.text and rows[*][text]: every row of an import is the same field to the owner.
type exception struct {
	Rule  int    `json:"rule"`
	Page  string `json:"page"`
	Field string `json:"field"`
}

var (
	siteRE = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$`) // core.SiteRE
	pageRE = regexp.MustCompile(`^/[^\x00-\x1f\x7f?*]{0,199}\*?$`)
	starRE = regexp.MustCompile(`(^|[.\[])\*($|[.\]])`)
	keyRE  = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

// isField: a name as the log has them, or one with a * in the place of a number.
func isField(s string) bool {
	for range 2 { // neighbors share a dot
		s = starRE.ReplaceAllString(s, "${1}0${2}")
	}
	return nameRE.MatchString(s)
}

// readConfig reads and checks the settings. The error names the place, for the status.
func readConfig(path string) (config, []byte, error) {
	f, err := os.Open(path)
	if err != nil {
		return config{}, nil, errors.New("the file cannot be read")
	}
	defer f.Close()
	raw, err := io.ReadAll(io.LimitReader(f, maxConfig+1))
	if err != nil || len(raw) > maxConfig {
		return config{}, nil, errors.New("the file cannot be read")
	}
	c, err := parseConfig(raw)
	return c, raw, err
}

func parseConfig(raw []byte) (config, error) {
	var c config
	d := json.NewDecoder(bytes.NewReader(raw))
	d.DisallowUnknownFields()
	if err := d.Decode(&c); err != nil {
		return config{}, errors.New("not the JSON that was expected")
	}
	if _, err := d.Token(); err != io.EOF {
		return config{}, errors.New("not the JSON that was expected")
	}
	if c.V != 1 {
		return config{}, errors.New("v: not 1")
	}
	if c.Limit < 1 || c.Limit > MaxBody {
		return config{}, fmt.Errorf("limit: not 1 to %d", MaxBody)
	}
	for name, s := range c.Sites {
		if !siteRE.MatchString(name) {
			return config{}, errors.New("sites: a name that no site can have")
		}
		if _, ok := profiles[s.Profile]; !ok {
			return config{}, fmt.Errorf("sites.%s.profile: unknown", name)
		}
		if len(s.Allow) > maxAllowed {
			return config{}, fmt.Errorf("sites.%s.allow: more than %d", name, maxAllowed)
		}
		for i, x := range s.Allow {
			if what := x.wrong(); what != "" {
				return config{}, fmt.Errorf("sites.%s.allow[%d].%s", name, i, what)
			}
		}
	}
	for name, p := range c.Pass {
		if !siteRE.MatchString(name) {
			return config{}, errors.New("pass: a name that no site can have")
		}
		if what := p.wrong(); what != "" {
			return config{}, fmt.Errorf("pass.%s.%s", name, what)
		}
	}
	return c, nil
}

// wrong names the part of a check page that cannot be used, or "".
func (p checkPage) wrong() string {
	switch {
	case !keyRE.MatchString(p.Key):
		return "key"
	case p.Since < 1: // it is off
		return "since"
	}
	return ""
}

// wrong names the part of an exception that cannot be used, or "".
func (x exception) wrong() string {
	switch {
	case x.Rule != allRules && (x.Rule < 200000 || x.Rule > 200099) && (x.Rule < 911000 || x.Rule > 948999): // the others keep the score
		return "rule"
	case !pageRE.MatchString(x.Page):
		return "page"
	case x.Field != "" && (x.Rule == allRules || !isField(x.Field)):
		return "field"
	}
	return ""
}

// covers: the page itself, or everything that begins with it when it ends with *.
func (x exception) covers(page string) bool {
	if start, ok := strings.CutSuffix(x.Page, "*"); ok {
		return strings.HasPrefix(page, start)
	}
	return x.Page == page
}

// apply takes the field away from the rule wherever a field of that name was sent, or takes the whole rule away. Some rules read the whole body next to its fields,
// and would find the same thing there again.
func (x exception) apply(tx transaction) {
	if x.Field == "" {
		tx.RemoveRuleByID(x.Rule)
		return
	}
	var all *regexp.Regexp // the engine compares names without regard to capitals, with and without this
	if strings.Contains(x.Field, "*") {
		all = regexp.MustCompile(`(?i)^` + strings.ReplaceAll(regexp.QuoteMeta(x.Field), `\*`, `[0-9]+`) + `$`)
	}
	for _, v := range named {
		tx.RemoveRuleTargetByID(x.Rule, v, x.Field, all)
	}
	tx.RemoveRuleTargetByID(x.Rule, variables.RequestBody, "", nil)
}

// allowed are the exceptions for a page, and whether its body is looked at.
func (s site) allowed(page string) (rules []exception, body bool) {
	body = true
	for _, x := range s.Allow {
		if !x.covers(page) {
			continue
		}
		if x.Rule == allRules {
			body = false
		} else {
			rules = append(rules, x)
		}
	}
	return rules, body
}
