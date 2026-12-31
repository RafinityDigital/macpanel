package traffic

import (
	"encoding/json"
	"fmt"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// GuardRound is what Run does every ten seconds.
func GuardRound(a *core.App) {
	_ = Collect(a)
	guard(a)
}

type BodyGroup = bodyGroup

// GroupBody takes the rows and the list of what is allowed as the CLI writes them.
func GroupBody(rows []string, allow string) ([]BodyGroup, string, bool) {
	list, ok := []bodyRow{}, []bodyAllow{}
	for _, r := range rows {
		var x bodyRow
		if err := json.Unmarshal([]byte(r), &x); err != nil {
			panic(err)
		}
		list = append(list, x)
	}
	if err := json.Unmarshal([]byte(allow), &ok); err != nil {
		panic(err)
	}
	g, s, more := groupBody(list, ok)
	return g, fmt.Sprint(s.Big, s.Fields, s.Busy, s.Encoded), more
}

func BodyPage(u string) (page, allow string) {
	page = bodyPage(u)
	return page, allowPage(page)
}

func BodyPageOK(page string) bool { return bodyPageOK(page) }
