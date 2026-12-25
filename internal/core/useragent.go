package core

import "strings"

// UAInfo reduces a User-Agent to a browser name and an operating system. Unrecognized values come back empty (not guessed), so that the UI shows "-".
func UAInfo(ua string) (browser, os string) {
	l := strings.ToLower(ua)
	for _, b := range [][2]string{{"edg/", "Edge"}, {"edgios", "Edge"}, {"firefox", "Firefox"}, {"fxios", "Firefox"}, {"opr/", "Opera"}, {"crios", "Chrome"}, {"chrome", "Chrome"}, {"safari", "Safari"}} {
		if strings.Contains(l, b[0]) {
			browser = b[1]
			break
		}
	}
	for _, o := range [][2]string{{"iphone", "iOS"}, {"ipad", "iPadOS"}, {"android", "Android"}, {"windows", "Windows"}, {"mac os", "macOS"}, {"cros", "ChromeOS"}, {"linux", "Linux"}} {
		if strings.Contains(l, o[0]) {
			os = o[1]
			break
		}
	}
	return browser, os
}

// uaSep separates the browser and the operating system in the detail column of the login audit.
const uaSep = " · "

// UADetail: a summary of the User-Agent for the detail column of the login audit, e.g. "Chrome · macOS". Empty when it is not recognized. Only the names of
// the browser and the OS are stored, not the raw User-Agent.
func UADetail(ua string) string {
	b, o := UAInfo(ua)
	if b == "" && o == "" {
		return ""
	}
	return b + uaSep + o
}

// ParseUADetail reads a UADetail back. Old details (e.g. "password") give empty values.
func ParseUADetail(d string) (browser, os string) {
	b, o, ok := strings.Cut(d, uaSep)
	if !ok {
		return "", ""
	}
	return b, o
}
