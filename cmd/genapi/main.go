// Command genapi writes (or checks) docs/openapi.json and ui/src/api.gen.ts from the Go route table, and the Indonesian (id) dictionary of server error
// messages (ui/src/i18n/locales/parts/err.id.ts) from internal/core/errtexts.go. In the other direction: the sentences of the phone messages
// (internal/overview/notify_text_gen.go) from the UI dictionary.
//
//	go run ./cmd/genapi          write the files
//	go run ./cmd/genapi -check   fail (exit 1) if a file on disk differs from what it should be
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
	fillInputs(ops, server.Routes())
	spec, err := apispec.OpenAPI(ops)
	if err != nil {
		fmt.Fprintln(os.Stderr, "genapi:", err)
		os.Exit(2)
	}
	push, err := pushDict(uiPartsDir)
	if err != nil {
		fmt.Fprintln(os.Stderr, "genapi:", err)
		os.Exit(2)
	}
	files := map[string][]byte{"docs/openapi.json": spec, "ui/src/api.gen.ts": apispec.TypeScript(ops), errDictPath: errDictID(), pushDictPath: push}
	bad := false
	for _, name := range []string{"docs/openapi.json", "ui/src/api.gen.ts", errDictPath, pushDictPath} {
		want := files[name]
		if *check {
			got, err := os.ReadFile(name)
			if err != nil || !bytes.Equal(got, want) {
				from := "rute Go"
				if name == pushDictPath {
					from = "kamus UI"
				}
				fmt.Fprintf(os.Stderr, "genapi: %s does not match %s. Run: make gen-api\n", name, from)
				bad = true
			}
			continue
		}
		if err := os.WriteFile(name, want, 0o644); err != nil {
			fmt.Fprintln(os.Stderr, "genapi:", err)
			os.Exit(2)
		}
		fmt.Printf("written: %s\n", name)
	}
	fmt.Printf("%d API operations, %d server messages\n", len(ops), len(core.ErrTexts))
	if bad {
		os.Exit(1)
	}
}
