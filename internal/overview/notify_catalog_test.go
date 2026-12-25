package overview

import (
	"errors"
	"net/http"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
)

type downTransport struct{}

func (downTransport) RoundTrip(*http.Request) (*http.Response, error) {
	return nil, errors.New("connection refused")
}

// This message appears on the Notifications card; without a catalog entry the English interface shows the Indonesian text.
func TestConnectFailureIsInTheCatalog(t *testing.T) {
	err := send(&http.Client{Transport: downTransport{}}, true, config{Server: "https://ntfy.example.com", Topic: "topik-rahasia-panjang"}, "a", "b", "test")
	if err == nil {
		t.Fatal("should fail")
	}
	if code, args := core.ErrCode(err.Error()); code != "err.overview.could_not_reach_server" || args["reason"] == "" {
		t.Fatalf("not in the catalog: %q -> %q %v", err, code, args)
	}
}
