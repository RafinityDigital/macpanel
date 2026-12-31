package inspect

import (
	"io/fs"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync"

	"github.com/corazawaf/coraza/v3/experimental/plugins"
	"github.com/corazawaf/coraza/v3/experimental/plugins/plugintypes"
	"github.com/corazawaf/coraza/v3/types/variables"
)

// Some things that programs put into a field look like an attack every time. shape says what one of them is, from the first character to the last, so that nothing else can
// come along with it, and which rules are wrong about it.
type shape struct {
	all   *regexp.Regexp
	rules func() []int
}

var shapes = map[string]shape{
	// A signature that was drawn, a photo that was cropped: data:image/png;base64,... Five rules object to how it begins. The rest is letters and digits, and has nothing for the
	// others. SVG is not in it, because it can hold scripts.
	"picture": {regexp.MustCompile(`^data:image/(?:png|jpe?g|gif|webp|avif);base64,[A-Za-z0-9+/]+={0,2}$`), attackRules},
	// A query of GraphQL: "$first" is not a word of MongoDB, and "{ node {" does not start a program. One with a text in quotes is not in it, because anything can be in there.
	"graphql": {regexp.MustCompile(`^\s*(?:(?:query|mutation|subscription|fragment)\b|\{)(?:[\w\s{}()\[\]:!,.@=-]|\$[A-Za-z_])*$`), func() []int { return []int{932235, 932370, 942290} }},
}

// maxShapes in one request. Each one costs time in every rule, so more than these are looked at like any other field.
const maxShapes = 10

// isOnly is the action isonly:<shape> in rules/before.conf: the rules of the shape pass over the field that was matched, if it has that shape and nothing else.
type isOnly struct{ shape }

func (a *isOnly) Init(_ plugintypes.RuleMetadata, name string) error {
	a.shape = shapes[name] // rules/before.conf is ours, and the tests need both
	return nil
}

func (*isOnly) Type() plugintypes.ActionType { return plugintypes.ActionTypeNondisruptive }

func (a *isOnly) Evaluate(_ plugintypes.RuleMetadata, state plugintypes.TransactionState) {
	tx, ok := state.(transaction)
	if !ok {
		return
	}
	_, name, _ := strings.Cut(tx.Variables().MatchedVarName().Get(), ":")
	// A field can be sent twice, and then the exception would be for both.
	values := slices.Concat(tx.Variables().ArgsGet().Get(name), tx.Variables().ArgsPost().Get(name))
	if len(values) == 0 || slices.ContainsFunc(values, func(s string) bool { return !a.all.MatchString(s) }) {
		return
	}
	const count = "mp_shapes"
	if len(tx.Variables().TX().Get(count)) >= maxShapes {
		return
	}
	tx.Variables().TX().Add(count, "1")
	for _, id := range a.rules() {
		for _, v := range []variables.RuleVariable{variables.Args, variables.ArgsGet, variables.ArgsPost} {
			tx.RemoveRuleTargetByID(id, v, name, nil)
		}
	}
}

// addActions makes isonly known to the engine. Not in init, because every other command of the panel would pay for it.
var addActions = sync.OnceFunc(func() {
	plugins.RegisterAction("isonly", func() plugintypes.Action { return &isOnly{} })
})

// attackRules are the numbers of the rules 930000 to 944999.
var attackRules = sync.OnceValue(func() []int {
	var ids []int
	idRE := regexp.MustCompile(`"id:(9[34]\d{4}),`)
	names, _ := fs.Glob(files, "crs/rules/REQUEST-9[34]*.conf")
	for _, name := range names {
		b, _ := fs.ReadFile(files, name)
		for _, m := range idRE.FindAllSubmatch(b, -1) {
			if id, err := strconv.Atoi(string(m[1])); err == nil && id < 945000 {
				ids = append(ids, id)
			}
		}
	}
	return ids
})
