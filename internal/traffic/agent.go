package traffic

import (
	"regexp"
	"strings"
)

// Who sent a request, from the browser name that it gave. Anyone can claim any name, so this is a statistic and never a check.

type agent struct{ Bot, Browser, System, Device string }

type named struct{ sign, name string }

// The first sign that is found decides: most browsers also carry the names of others.
var (
	bots = []named{
		{"googlebot", "Googlebot"}, {"google-inspectiontool", "Google"}, {"adsbot-google", "Google Ads"}, {"bingbot", "Bing"}, {"yandexbot", "Yandex"}, {"baiduspider", "Baidu"},
		{"duckduckbot", "DuckDuckGo"}, {"applebot", "Apple"}, {"gptbot", "OpenAI"}, {"oai-searchbot", "OpenAI"}, {"chatgpt-user", "ChatGPT"}, {"claudebot", "Anthropic"},
		{"claude-user", "Claude"}, {"perplexitybot", "Perplexity"}, {"ccbot", "Common Crawl"}, {"bytespider", "ByteDance"}, {"amazonbot", "Amazon"}, {"meta-externalagent", "Meta"},
		{"facebookexternalhit", "Facebook"}, {"twitterbot", "X"}, {"whatsapp", "WhatsApp"}, {"telegrambot", "Telegram"}, {"slackbot", "Slack"}, {"discordbot", "Discord"},
		{"linkedinbot", "LinkedIn"}, {"ahrefsbot", "Ahrefs"}, {"semrushbot", "Semrush"}, {"mj12bot", "Majestic"}, {"dotbot", "Moz"}, {"petalbot", "Petal"},
		{"uptimerobot", "UptimeRobot"}, {"uptime-kuma", "Uptime Kuma"}, {"github-hookshot", "GitHub"}, {"censys", "Censys"}, {"zgrab", "ZGrab"}, {"masscan", "masscan"}, {"nmap", "Nmap"},
		{"sqlmap", "sqlmap"}, {"nikto", "Nikto"}, {"nuclei", "Nuclei"}, {"wpscan", "WPScan"}, {"headlesschrome", "Headless Chrome"}, {"curl/", "curl"}, {"wget/", "Wget"},
		{"python", "Python"}, {"go-http-client", "Go"}, {"okhttp", "OkHttp"}, {"axios", "Axios"}, {"node", "Node.js"}, {"java/", "Java"}, {"guzzlehttp", "PHP"}, {"postmanruntime", "Postman"},
	}
	anyBot   = regexp.MustCompile(`bot\b|crawl|spider|slurp|scan|monitor|preview|fetch|http-?client|libwww`)
	browsers = []named{
		{"edg", "Edge"}, {"opr/", "Opera"}, {"samsungbrowser", "Samsung Internet"}, {"yabrowser", "Yandex"}, {"vivaldi", "Vivaldi"}, {"firefox/", "Firefox"}, {"fxios", "Firefox"},
		{"crios", "Chrome"}, {"; wv)", "Android WebView"}, {"chrome/", "Chrome"}, {"version/", "Safari"},
	}
	systems = []named{{"iphone", "iOS"}, {"ipad", "iPadOS"}, {"android", "Android"}, {"windows", "Windows"}, {"cros", "ChromeOS"}, {"mac os x", "macOS"}, {"linux", "Linux"}}
)

func find(list []named, s string) string {
	for _, x := range list {
		if strings.Contains(s, x.sign) {
			return x.name
		}
	}
	return ""
}

// parseAgent: Bot is empty for a browser; "?" is a program without a name that we know. The devices are ids with a text in the UI.
func parseAgent(ua string) agent {
	s := strings.ToLower(ua)
	if b := find(bots, s); b != "" {
		return agent{Bot: b}
	}
	if !strings.Contains(s, "mozilla/") && !strings.Contains(s, "opera") || anyBot.MatchString(s) {
		return agent{Bot: "?"}
	}
	a := agent{Browser: find(browsers, s), System: find(systems, s), Device: "desktop"}
	switch {
	case a.System == "iPadOS", a.System == "Android" && !strings.Contains(s, "mobile"):
		a.Device = "tablet"
	case a.System == "iOS", a.System == "Android":
		a.Device = "phone"
	case a.System == "":
		a.Device = "?"
	}
	if a.Browser == "" {
		a.Browser = "?"
	}
	if a.System == "" {
		a.System = "?"
	}
	return a
}
