// Package qr makes QR codes as described in ISO/IEC 18004: byte mode, error correction level M, the smallest size that fits. The 2FA setup uses it in
// the browser and in the terminal. It is our own code so that a 2FA key never passes through an outside service.
package qr

import "strings"

// Code is a square matrix, true = black, without the margin. Whoever draws it adds a white margin of Quiet modules on each side.
type Code [][]bool

// Quiet is the width of the white margin that the standard asks for. Without it scanners often do not find the code.
const Quiet = 4

// Error correction level M for versions 1 to 40: length per block and number of blocks.
var (
	eccLen    = [40]int{10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28}
	eccBlocks = [40]int{1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49}
)

// Encode returns false when the text does not fit in the largest code (2331 bytes).
func Encode(text string) (Code, bool) {
	for v := 1; v <= 40; v++ {
		lenBits := 8
		if v > 9 {
			lenBits = 16
		}
		g := newGrid(v)
		total := g.free / 8
		data := total - eccLen[v-1]*eccBlocks[v-1]
		if 4+lenBits+8*len(text) <= 8*data {
			g.fill(interleave(pack(text, lenBits, data), v, total))
			g.pickMask()
			return g.Code, true
		}
	}
	return nil, false
}

// Rows returns one string per row, "1" = black. This is the form sent to the browser.
func (c Code) Rows() []string {
	out := make([]string, len(c))
	for y, row := range c {
		b := []byte(strings.Repeat("0", len(row)))
		for x, black := range row {
			if black {
				b[x] = '1'
			}
		}
		out[y] = string(b)
	}
	return out
}

// Terminal draws the code with half blocks, two rows of modules per line of text, margin included. Black on white is set explicitly: otherwise a dark
// terminal theme inverts the colours, and some scanners refuse an inverted code.
func (c Code) Terminal() string {
	black := func(x, y int) bool {
		x, y = x-Quiet, y-Quiet
		return x >= 0 && y >= 0 && x < len(c) && y < len(c) && c[y][x]
	}
	n := len(c) + 2*Quiet
	var b strings.Builder
	for y := 0; y < n; y += 2 {
		b.WriteString("\x1b[38;5;16;48;5;231m")
		for x := range n {
			switch top, low := black(x, y), black(x, y+1); {
			case top && low:
				b.WriteRune('█')
			case top:
				b.WriteRune('▀')
			case low:
				b.WriteRune('▄')
			default:
				b.WriteByte(' ')
			}
		}
		b.WriteString("\x1b[0m\n")
	}
	return b.String()
}

// grid is a matrix being filled. fixed marks the function patterns (finders, timing lines, format, version), which hold no data and are not masked.
type grid struct {
	Code
	fixed [][]bool
	free  int
}

func (g *grid) set(x, y int, black bool) {
	if !g.fixed[y][x] {
		g.fixed[y][x] = true
		g.free--
	}
	g.Code[y][x] = black
}

// ring draws concentric squares around (cx, cy): a module at distance d from the centre is black unless d is in white.
func (g *grid) ring(cx, cy, radius int, white ...int) {
	n := len(g.Code)
	for y := max(cy-radius, 0); y <= min(cy+radius, n-1); y++ {
		for x := max(cx-radius, 0); x <= min(cx+radius, n-1); x++ {
			d, black := max(x-cx, cx-x, y-cy, cy-y), true
			for _, w := range white {
				black = black && d != w
			}
			g.set(x, y, black)
		}
	}
}

func newGrid(v int) *grid {
	n := 17 + 4*v
	g := &grid{free: n * n}
	for range n {
		g.Code, g.fixed = append(g.Code, make([]bool, n)), append(g.fixed, make([]bool, n))
	}
	for i := range n {
		g.set(i, 6, i%2 == 0)
		g.set(6, i, i%2 == 0)
	}
	g.ring(3, 3, 4, 2, 4)
	g.ring(n-4, 3, 4, 2, 4)
	g.ring(3, n-4, 4, 2, 4)
	if v > 1 {
		k := v/7 + 2
		step := (v*8 + k*3 + 5) / (k*4 - 4) * 2
		at := []int{6}
		for i := k - 2; i >= 0; i-- {
			at = append(at, n-7-i*step)
		}
		for i, x := range at {
			for j, y := range at {
				if last := k - 1; !(i == 0 && j == 0 || i == 0 && j == last || i == last && j == 0) { // three corners already hold a finder
					g.ring(x, y, 2, 1)
				}
			}
		}
	}
	if v > 6 {
		bits := bch(v, 12, 0x1F25)
		for i := range 18 {
			a, b, on := n-11+i%3, i/3, bits>>i&1 == 1
			g.set(a, b, on)
			g.set(b, a, on)
		}
	}
	g.format(0) // reserves the space now; it is written again once the mask is chosen
	return g
}

// bch returns the value followed by its remainder of n bits.
func bch(v, n, poly int) int {
	r := v
	for range n {
		r = r<<1 ^ r>>(n-1)*poly
	}
	return v<<n | r
}

// format writes the error correction level (M = 00) and the mask number, twice.
func (g *grid) format(mask int) {
	bits, n := bch(mask, 10, 0x537)^0x5412, len(g.Code)
	for i := range 15 {
		on := bits>>i&1 == 1
		switch {
		case i < 6:
			g.set(8, i, on)
		case i < 8:
			g.set(8, i+1, on)
		case i == 8:
			g.set(7, 8, on)
		default:
			g.set(14-i, 8, on)
		}
		if i < 8 {
			g.set(n-1-i, 8, on)
		} else {
			g.set(8, n-15+i, on)
		}
	}
	g.set(8, n-8, true)
}

// pack returns the byte mode marker, the length, the text, a terminator of 4 bits, and the standard padding up to size.
func pack(text string, lenBits, size int) []byte {
	out, acc, have := make([]byte, 0, size), 0, 0
	put := func(v, bits int) {
		acc, have = acc<<bits|v, have+bits
		for ; have >= 8; have -= 8 {
			out = append(out, byte(acc>>(have-8)))
		}
		acc &= 1<<have - 1
	}
	put(4, 4)
	put(len(text), lenBits)
	for i := range len(text) {
		put(int(text[i]), 8)
	}
	put(0, 4)
	for pad := byte(0xEC); len(out) < size; pad ^= 0xEC ^ 0x11 {
		out = append(out, pad)
	}
	return out
}

// interleave splits the data into blocks, adds the error correction of each block, and interleaves them. The last blocks are one byte longer when the
// data does not divide evenly.
func interleave(data []byte, v, total int) []byte {
	n, el := eccBlocks[v-1], eccLen[v-1]
	short := total/n - el
	var blocks, checks [][]byte
	for i := range n {
		size := short
		if i >= n-total%n {
			size++
		}
		blocks, checks = append(blocks, data[:size]), append(checks, ecc(data[:size], el))
		data = data[size:]
	}
	out := make([]byte, 0, total)
	for i := range short + 1 {
		for _, b := range blocks {
			if i < len(b) {
				out = append(out, b[i])
			}
		}
	}
	for i := range el {
		for _, c := range checks {
			out = append(out, c[i])
		}
	}
	return out
}

// mul multiplies in GF(2^8) with the polynomial 0x11D.
func mul(a, b byte) byte {
	var r byte
	for ; b > 0; b >>= 1 {
		r ^= a * (b & 1)
		a = a<<1 ^ a>>7*0x1D
	}
	return r
}

// ecc returns n bytes of Reed-Solomon error correction.
func ecc(data []byte, n int) []byte {
	gen, root := make([]byte, n), byte(1)
	gen[n-1] = 1
	for range n {
		for j := range gen {
			gen[j] = mul(gen[j], root)
			if j+1 < n {
				gen[j] ^= gen[j+1]
			}
		}
		root = mul(root, 2)
	}
	rem := make([]byte, n)
	for _, b := range data {
		f := b ^ rem[0]
		rem = append(rem[1:], 0)
		for j := range rem {
			rem[j] ^= mul(gen[j], f)
		}
	}
	return rem
}

// fill places the bits in a zigzag from the bottom right, two columns at a time, skipping the vertical timing line in column 6.
func (g *grid) fill(data []byte) {
	n, i := len(g.Code), 0
	for right := n - 1; right > 0; right -= 2 {
		if right == 6 {
			right--
		}
		for k := range n {
			y := k
			if (right+1)&2 == 0 {
				y = n - 1 - k
			}
			for _, x := range []int{right, right - 1} {
				if !g.fixed[y][x] && i < 8*len(data) {
					g.Code[y][x] = data[i/8]>>(7-i%8)&1 == 1
					i++
				}
			}
		}
	}
}

func masked(m, x, y int) bool {
	switch m {
	case 0:
		return (x+y)%2 == 0
	case 1:
		return y%2 == 0
	case 2:
		return x%3 == 0
	case 3:
		return (x+y)%3 == 0
	case 4:
		return (x/3+y/2)%2 == 0
	case 5:
		return x*y%2+x*y%3 == 0
	case 6:
		return (x*y%2+x*y%3)%2 == 0
	}
	return ((x+y)%2+x*y%3)%2 == 0
}

func (g *grid) mask(m int) {
	for y, row := range g.Code {
		for x := range row {
			if !g.fixed[y][x] && masked(m, x, y) {
				row[x] = !row[x]
			}
		}
	}
	g.format(m)
}

// pickMask uses the mask with the lowest penalty: large plain areas and patterns that look like a finder confuse scanners.
func (g *grid) pickMask() {
	best, low := 0, -1
	for m := range 8 {
		g.mask(m)
		if p := g.penalty(); low < 0 || p < low {
			best, low = m, p
		}
		g.mask(m) // applying it twice undoes it
	}
	g.mask(best)
}

func (c Code) penalty() int {
	n, sum, dark := len(c), 0, 0
	line := func(at func(int) bool) {
		run, last := 0, 0
		for i := range n {
			bit := 0
			if at(i) {
				bit = 1
			}
			if i > 0 && bit == last&1 {
				run++
			} else {
				run = 1
			}
			last = (last<<1 | bit) & 0x7FF
			if run == 5 {
				sum += 3
			} else if run > 5 {
				sum++
			}
			if i >= 10 && (last == 0x5D0 || last == 0x05D) {
				sum += 40
			}
		}
	}
	for i := range n {
		line(func(j int) bool { return c[i][j] })
		line(func(j int) bool { return c[j][i] })
		for j := range n {
			if c[i][j] {
				dark++
			}
			if i > 0 && j > 0 && c[i][j] == c[i-1][j] && c[i][j] == c[i][j-1] && c[i][j] == c[i-1][j-1] {
				sum += 3
			}
		}
	}
	off := dark*20 - n*n*10
	return sum + max(off, -off)/(n*n)*10
}
