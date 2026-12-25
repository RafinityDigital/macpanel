package crypto

import (
	"testing"
	"time"
)

func TestTOTPRFC6238Vectors(t *testing.T) {
	secret := []byte("12345678901234567890")
	for ts, want := range map[int64]string{59: "287082", 1111111109: "081804", 1234567890: "005924", 2000000000: "279037"} {
		if got := TotpAt(secret, ts/30); got != want {
			t.Errorf("T=%d: got %s want %s", ts, got, want)
		}
	}
}

func TestTOTPReplayAndWindow(t *testing.T) {
	s := []byte("12345678901234567890")
	now := time.Unix(1111111109, 0)
	step, ok := VerifyTOTP(s, "081804", now, 0)
	if !ok || step != 1111111109/30 {
		t.Fatal("a valid code was rejected")
	}
	if _, ok := VerifyTOTP(s, "081804", now, step); ok {
		t.Fatal("a replay was accepted")
	}
	if _, ok := VerifyTOTP(s, "000000", now, 0); ok {
		t.Fatal("a wrong code was accepted")
	}
	if _, ok := VerifyTOTP(s, TotpAt(s, now.Unix()/30-3), now, 0); ok {
		t.Fatal("a code outside the window was accepted")
	}
}

func TestPasswordHash(t *testing.T) {
	h := HashPassword("rahasia-panjang-1")
	if !VerifyPassword(h, "rahasia-panjang-1") || VerifyPassword(h, "rahasia-panjang-2") || VerifyPassword("rusak", "x") {
		t.Fatal("password verification is wrong")
	}
	h1, h2 := HashPassword("a"), HashPassword("a")
	if h1 == h2 {
		t.Fatal("the salt is not random")
	}
}

// Every argon2id computation uses 64 MiB; a burst of logins from clients without an account must not take 64 MiB per connection.
func TestArgonHashingIsBounded(t *testing.T) {
	h := HashPassword("rahasia-panjang-1")
	for i := 0; i < cap(argonSlots); i++ {
		argonSlots <- struct{}{} // all slots are taken
	}
	done := make(chan bool, 1)
	go func() { done <- VerifyPassword(h, "rahasia-panjang-1") }()
	select {
	case <-done:
		t.Fatal("a computation above the limit should wait for its turn")
	case <-time.After(400 * time.Millisecond):
	}
	for i := 0; i < cap(argonSlots); i++ {
		<-argonSlots
	}
	select {
	case ok := <-done:
		if !ok {
			t.Fatal("once it gets its turn, the result should still be correct")
		}
	case <-time.After(10 * time.Second):
		t.Fatal("it never got its turn")
	}
	if n := cap(argonSlots) * argonM / 1024; n > 256 {
		t.Fatalf("the argon2 memory limit of %d MiB is too large", n)
	}
}
