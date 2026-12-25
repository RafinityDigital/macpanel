//go:build !darwin

package fwhelper

import (
	"errors"
	"net"
)

// PeerUID is only supported on macOS; everywhere else the request is always rejected (fail closed).
func PeerUID(net.Conn) (int, error) {
	return -1, errors.New("pemeriksaan pemanggil hanya didukung di macOS")
}
