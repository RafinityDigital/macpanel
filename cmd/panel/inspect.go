package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"syscall"

	"github.com/RafinityDigital/macpanel/internal/inspect"
)

// runInspect is `panel inspect`, the process that looks at what visitors send (internal/inspect). It has its own flags and is called before anything of the panel is
// prepared: no database, no keys of the panel. It returns the exit code: 0 when it was asked to stop, 1 when it could not run, 2 for a wrong call.
func runInspect(args []string) int {
	reload := make(chan os.Signal, 1)
	signal.Notify(reload, syscall.SIGHUP) // first of all: without this, SIGHUP ends a process that is still starting
	fs := flag.NewFlagSet("panel inspect", flag.ContinueOnError)
	var o inspect.Options
	fs.StringVar(&o.Config, "config", "", tr("berkas setelan, ditulis macpanel", "file with the settings, written by macpanel"))
	fs.StringVar(&o.Log, "log", "", tr("berkas catatan", "file for the log"))
	fs.StringVar(&o.Run, "run", "", tr("folder untuk soket, hanya untuk pengguna ini (0700)", "folder for the sockets, for this user only (0700)"))
	if err := fs.Parse(args); errors.Is(err, flag.ErrHelp) {
		return 0
	} else if err != nil {
		return 2
	}
	if o.Config == "" || o.Log == "" || o.Run == "" || fs.NArg() > 0 {
		fmt.Fprintln(os.Stderr, "panel:", tr("pakai:", "usage:"), "panel inspect --config F --log F --run D")
		return 2
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, syscall.SIGINT)
	defer stop()
	if err := inspect.Run(ctx, o, reload); err != nil {
		fmt.Fprintln(os.Stderr, "panel:", err)
		return 1
	}
	return 0
}
