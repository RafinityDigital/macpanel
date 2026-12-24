package main

import (
	"bytes"
	"encoding/json"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// errDictPath: kamus id pesan galat server, diturunkan dari katalog Go supaya teks id selalu sama persis dengan pesan
// yang dikirim server (UI mencocokkan pesan mentah ke kode lewat kamus ini). Terjemahan en ditulis tangan di err.en.ts.
const errDictPath = "ui/src/i18n/locales/parts/err.id.ts"

func quote(s string) string {
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(s)
	return string(bytes.TrimRight(b.Bytes(), "\n"))
}

func errDictID() []byte {
	var b bytes.Buffer
	b.WriteString("// DIHASILKAN oleh `make gen-api` dari internal/core/errtexts.go. Jangan disunting; ubah katalog Go lalu jalankan ulang.\n")
	b.WriteString("const err: Record<string, string> = {\n")
	for _, e := range core.ErrTexts {
		b.WriteString("  " + quote(e.Code) + ": " + quote(e.Msg) + ",\n")
	}
	b.WriteString("};\n\nexport default err;\n")
	return b.Bytes()
}
