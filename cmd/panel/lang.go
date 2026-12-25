package main

import "os"

// lang is the output language of this command. The default is Indonesian, as for `lab`; the installer, which is in English, sets MACPANEL_LANG=en, and
// --lang overrides both.
var lang = map[bool]string{true: "en", false: "id"}[os.Getenv("MACPANEL_LANG") == "en"]

func tr(id, en string) string {
	if lang == "en" {
		return en
	}
	return id
}
