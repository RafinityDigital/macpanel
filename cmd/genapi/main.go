// Command genapi menulis (atau memeriksa) docs/openapi.json dan ui/src/api.gen.ts dari tabel rute Go, serta kamus id
// pesan galat server (ui/src/i18n/locales/parts/err.id.ts) dari internal/core/errtexts.go.
//
//	go run ./cmd/genapi          tulis berkas
//	go run ./cmd/genapi -check   gagal (exit 1) bila berkas di disk berbeda dari yang seharusnya
package main

import (
	"bytes"
	"flag"
	"fmt"
	"os"

	"github.com/RafinityDigital/macpanel/internal/apispec"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
)

func main() {
	check := flag.Bool("check", false, "hanya periksa, jangan menulis")
	flag.Parse()
	ops, err := apispec.Ops(server.Routes())
	if err != nil {
		fmt.Fprintln(os.Stderr, "genapi:", err)
		os.Exit(2)
	}
	spec, err := apispec.OpenAPI(ops)
	if err != nil {
		fmt.Fprintln(os.Stderr, "genapi:", err)
		os.Exit(2)
	}
	files := map[string][]byte{"docs/openapi.json": spec, "ui/src/api.gen.ts": apispec.TypeScript(ops), errDictPath: errDictID()}
	bad := false
	for _, name := range []string{"docs/openapi.json", "ui/src/api.gen.ts", errDictPath} {
		want := files[name]
		if *check {
			got, err := os.ReadFile(name)
			if err != nil || !bytes.Equal(got, want) {
				fmt.Fprintf(os.Stderr, "genapi: %s tidak sinkron dengan rute Go. Jalankan: make gen-api\n", name)
				bad = true
			}
			continue
		}
		if err := os.WriteFile(name, want, 0o644); err != nil {
			fmt.Fprintln(os.Stderr, "genapi:", err)
			os.Exit(2)
		}
		fmt.Printf("ditulis: %s\n", name)
	}
	fmt.Printf("%d operasi API, %d pesan galat\n", len(ops), len(core.ErrTexts))
	if bad {
		os.Exit(1)
	}
}
