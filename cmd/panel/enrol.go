package main

import (
	"bufio"
	"errors"
	"fmt"
	"os"
	"strings"

	"golang.org/x/term"

	"github.com/RafinityDigital/macpanel/internal/accounts"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/qr"
)

// passwordTries: a rejected password is asked for again, but not forever.
const passwordTries = 5

var errNoPassword = errors.New("no acceptable password was entered")

// newPassword reads a new password for the account name: one line from stdin, or typed twice in a terminal.
func newPassword(fromStdin bool, name string) string {
	rule := tr("kata sandi minimal 12 karakter dan tidak boleh sama dengan nama", "the password needs at least 12 characters and must differ from the name")
	if fromStdin {
		l, _ := bufio.NewReader(os.Stdin).ReadString('\n')
		pw := strings.TrimRight(l, "\r\n")
		if !accounts.PasswordOK(pw, name) {
			fatal(rule)
		}
		return pw
	}
	fd := int(os.Stdin.Fd())
	if !term.IsTerminal(fd) {
		fatal(tr("butuh terminal interaktif (atau --password-stdin)", "needs an interactive terminal (or --password-stdin)"))
	}
	say := func(s string) { fmt.Fprintln(os.Stderr, s) }
	pw, err := askPassword(name, say, func(prompt string) (string, error) {
		fmt.Fprint(os.Stderr, prompt)
		b, err := term.ReadPassword(fd)
		fmt.Fprintln(os.Stderr)
		return string(b), err
	})
	if err != nil {
		fatal(tr("kata sandi belum dibuat; jalankan perintah yang sama lagi", "no password was set; run the same command again"))
	}
	return pw
}

// askPassword states the rule before asking and after every rejected entry, then asks again. An error from read (the terminal was closed) ends it.
func askPassword(name string, say func(string), read func(prompt string) (string, error)) (string, error) {
	say(tr("Kata sandi: minimal 12 karakter, tidak sama dengan nama akun. Yang Anda ketik tidak ditampilkan.", "Password: at least 12 characters, different from the account name. What you type is not shown."))
	for range passwordTries {
		pw, err := read(tr("Kata sandi: ", "Password: "))
		if err != nil {
			return "", err
		}
		if !accounts.PasswordOK(pw, name) {
			if n := len([]rune(pw)); n < 12 {
				say(tr(fmt.Sprintf("Terlalu pendek: %d karakter, minimal 12. Coba lagi.", n), fmt.Sprintf("Too short: %d characters, at least 12 are needed. Try again.", n)))
			} else {
				say(tr("Tidak boleh sama dengan nama akun, dan paling panjang 256 karakter. Coba lagi.", "It must differ from the account name and have at most 256 characters. Try again."))
			}
			continue
		}
		again, err := read(tr("Ulangi    : ", "Repeat  : "))
		if err != nil {
			return "", err
		}
		if again == pw {
			return pw, nil
		}
		say(tr("Kedua isian tidak sama. Ketik lagi dari awal.", "The two entries differ. Type it again from the start."))
	}
	return "", errNoPassword
}

// login2FA is a new key with its recovery codes, in the form that is shown once and the form that is stored.
type login2FA struct {
	secret, sealed []byte
	codes, hashes  []string
}

func new2FA(key []byte) login2FA {
	k := login2FA{secret: crypto.NewTOTPSecret(), codes: crypto.NewRecoveryCodes(10)}
	k.sealed, _ = crypto.Seal(key, k.secret)
	for _, c := range k.codes {
		k.hashes = append(k.hashes, crypto.Sha256hex(c))
	}
	return k
}

// print shows everything once. The QR code needs a terminal that is wide enough; in a file or a pipe it would only be noise.
func (k login2FA) print(name string) {
	uri := crypto.OtpauthURI(name, k.secret)
	if fd := int(os.Stdout.Fd()); term.IsTerminal(fd) {
		if code, ok := qr.Encode(uri); ok {
			w, h, _ := term.GetSize(fd)
			fmt.Print("\n", qrBlock(code, w, h))
		}
	}
	fmt.Println(tr("Kunci untuk diketik di aplikasi autentikator (Enter a setup key, jenis time-based):", "Key to type into the authenticator app (Enter a setup key, time-based):"))
	fmt.Println("  ", crypto.B32.EncodeToString(k.secret))
	fmt.Println("URI:", uri)
	fmt.Println()
	fmt.Println(tr("Recovery code, masing-masing sekali pakai. SIMPAN sekarang: kunci dan kode ini tidak ditampilkan lagi.", "Recovery codes, each works once. SAVE them now: this key and these codes are not shown again."))
	for _, c := range k.codes {
		fmt.Println("  ", c)
	}
}

// qrBlock is the QR code with its instructions, for a window of w columns and h rows (0 = unknown). A window that is too narrow wraps every row and
// breaks the code; one that is too short only has to be enlarged.
func qrBlock(code qr.Code, w, h int) string {
	size := len(code) + 2*qr.Quiet
	if w > 0 && w < size {
		return tr(fmt.Sprintf("Jendela ini terlalu sempit untuk kode QR (butuh %d kolom), jadi pakai kunci di bawah.\n\n", size), fmt.Sprintf("This window is too narrow for the QR code (it needs %d columns), so use the key below.\n\n", size))
	}
	out := tr("Pindai dengan aplikasi autentikator di ponsel (Google Authenticator, Authy, 1Password):\n\n", "Scan this with an authenticator app on your phone (Google Authenticator, Authy, 1Password):\n\n") + code.Terminal() + "\n"
	if h > 0 && h <= (size+1)/2 {
		out += tr("Kodenya terpotong? Perbesar jendela Terminal sampai seluruh kotaknya terlihat.\n\n", "Is the code cut off? Enlarge the Terminal window until you see the whole square.\n\n")
	}
	return out
}
