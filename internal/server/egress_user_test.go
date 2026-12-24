package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Nama pengguna proxy boleh diawali tanda minus; sebagai argumen terpisah argparse mengiranya pilihan lain dan menolaknya.
func TestEgressAddAcceptsAUserThatStartsWithADash(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	c, b := o.Post("/api/egress/sources", `{"kind":"custom","scheme":"http","host":"up.example","up_port":3128,"user":"-abc","password":"Sandi-Uji-1"}`)
	if c != 200 || !strings.Contains(o.Calls(), "[--user=-abc]") || strings.Contains(o.Calls(), "[--user][-abc]") {
		t.Fatalf("%d %s %s", c, b, o.Calls())
	}
}
