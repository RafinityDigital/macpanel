package core

import (
	"regexp"
	"strings"
)

const secretWord = `(?:password|passwd|passphrase|kata_?sandi|secret|token|authorization|cookie|(?:api|app|access|private|encryption)[_-]?key)`

// App logs hold secrets in forms Scrub (key=value) does not know: JSON context, JSON inside text, PHP array dumps, and addresses with a password.
// Scrub itself is not widened, because the JSON that lab prints passes through it too.
var logSecrets = []struct {
	re *regexp.Regexp
	to string
}{
	{regexp.MustCompile(`(?i)(\\+"[^"\\]*` + secretWord + `[^"\\]*\\+"\s*:\s*\\+")[^"\\]*`), `${1}[disamarkan]`},
	{regexp.MustCompile(`(?i)("[^"\\]*` + secretWord + `[^"\\]*"\s*:\s*)(?:"(?:[^"\\]|\\.)*"?|[^\s,}\]]+)`), `${1}"[disamarkan]"`},
	{regexp.MustCompile(`(?i)('[^'\\]*` + secretWord + `[^'\\]*'\s*=>\s*)(?:'(?:[^'\\]|\\.)*'?|[^\s,)\]]+)`), `${1}'[disamarkan]'`},
	{regexp.MustCompile(`(://[^\s:/@]+:)[^\s/@]+@`), `${1}[disamarkan]@`},
}

var ansiRE = regexp.MustCompile(`\x1b\[[0-9;?]*[ -/]*[@-~]`)

// CleanLog prepares log text for the browser: terminal colours removed and secrets masked. Every log route uses it, since one viewer shows them all and can
// copy and download. It works per line, so an unclosed quote never swallows the lines after it.
func CleanLog(text string) string {
	lines := strings.Split(text, "\n")
	for i, l := range lines {
		l = ansiRE.ReplaceAllString(l, "")
		for _, s := range logSecrets {
			l = s.re.ReplaceAllString(l, s.to)
		}
		lines[i] = Scrub(l)
	}
	return strings.Join(lines, "\n")
}
