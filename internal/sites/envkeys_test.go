package sites

import (
	"slices"
	"testing"
)

func TestEnvNamesNeverTakesAValueForAName(t *testing.T) {
	text := "# APP_NOTE=x\n" +
		"APP_NAME=Shop\r\n" +
		"export APP_ENV = local\n" +
		"EMPTY=\nQUOTED=\"\"\nSINGLE=''\nCOMMENT= # later\n" +
		"SPACED=\"two words\" # note\n" +
		"PRIVATE_KEY=\"-----BEGIN KEY-----\nMIIEvQIBADANBg=\nSECRETLINE=abc\n-----END KEY-----\"\n" +
		"MIIEvLOOSE+/abc=\nlower_case=1\nBASE64LINE==\n" +
		"APP_NAME=Twice\n"
	order, filled, twice := envNames(text)
	if want := []string{"APP_NAME", "APP_ENV", "EMPTY", "QUOTED", "SINGLE", "COMMENT", "SPACED", "PRIVATE_KEY"}; !slices.Equal(order, want) {
		t.Errorf("names %v, want %v", order, want)
	}
	for k, want := range map[string]bool{"APP_NAME": true, "APP_ENV": true, "SPACED": true, "PRIVATE_KEY": true, "EMPTY": false, "QUOTED": false, "SINGLE": false, "COMMENT": false} {
		if filled[k] != want {
			t.Errorf("%s filled = %v", k, filled[k])
		}
	}
	if !slices.Equal(twice, []string{"APP_NAME"}) {
		t.Errorf("twice %v", twice)
	}
}

func TestEnvNamesWithAnEscapedQuoteOverLines(t *testing.T) {
	order, _, _ := envNames("A_KEY=\"one \\\" still\nINSIDE=1\nend\"\nB_KEY=1\n")
	if !slices.Equal(order, []string{"A_KEY", "B_KEY"}) {
		t.Errorf("%v", order)
	}
}
