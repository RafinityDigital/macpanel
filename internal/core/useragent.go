package core

import "strings"

// UAInfo meringkas User-Agent menjadi nama browser dan sistem operasi. Nilai yang tidak dikenali dikembalikan
// kosong (bukan tebakan), supaya UI menampilkan "-".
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

// uaSep memisahkan browser dan sistem operasi di kolom detail audit login.
const uaSep = " · "

// UADetail: ringkasan User-Agent untuk kolom detail audit login, mis. "Chrome · macOS". Kosong bila tidak dikenali.
// Hanya nama browser dan OS yang disimpan, bukan User-Agent mentah.
func UADetail(ua string) string {
	b, o := UAInfo(ua)
	if b == "" && o == "" {
		return ""
	}
	return b + uaSep + o
}

// ParseUADetail membaca kembali UADetail. Detail lama (mis. "password") menghasilkan nilai kosong.
func ParseUADetail(d string) (browser, os string) {
	b, o, ok := strings.Cut(d, uaSep)
	if !ok {
		return "", ""
	}
	return b, o
}
