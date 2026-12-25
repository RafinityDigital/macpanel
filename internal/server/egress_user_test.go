package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A proxy user name may start with a minus sign; as a separate argument argparse takes it for another option and refuses it.
func TestEgressAddAcceptsAUserThatStartsWithADash(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	c, b := o.Post("/api/egress/sources", `{"kind":"custom","scheme":"http","host":"up.example","up_port":3128,"user":"-abc","password":"Sandi-Uji-1"}`)
	if c != 200 || !strings.Contains(o.Calls(), "[--user=-abc]") || strings.Contains(o.Calls(), "[--user][-abc]") {
		t.Fatalf("%d %s %s", c, b, o.Calls())
	}
}
