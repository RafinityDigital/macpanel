package warp

import (
	"sync"

	"github.com/roqianjas/macpanel/internal/core"
)

// netMu: satu perubahan jaringan (proxy sistem, DNS terenkripsi, koneksi) pada satu waktu.
//
// Tindakan yang menyalakan atau mengubah mengambil a.Mu (satu aksi mutasi di seluruh panel) LALU kunci ini, selalu dalam urutan itu.
// Tindakan yang mematikan hanya mengambil kunci ini: pengembalian internet tidak boleh menunggu pembaruan atau pemulihan yang berjalan
// berjam-jam, tetapi tetap tidak menyela penyalaan yang sedang berlangsung.
func netMu(a *core.App) *sync.Mutex { return core.Local[sync.Mutex](a, "warp-net") }

// lockNet mengunci keduanya dan mengembalikan pembukanya.
func lockNet(a *core.App) func() {
	a.Mu.Lock()
	n := netMu(a)
	n.Lock()
	return func() { n.Unlock(); a.Mu.Unlock() }
}

// mutate = core.App.Mutate untuk perubahan jaringan.
func mutate(a *core.App, args []string) core.Result {
	defer lockNet(a)()
	defer a.MutGen.Add(1)
	return a.RunLab(args, "")
}

// turnOff menjalankan tindakan pengembalian tanpa antre di belakang pekerjaan lain.
func turnOff(a *core.App, args []string) core.Result {
	n := netMu(a)
	n.Lock()
	defer n.Unlock()
	defer a.MutGen.Add(1)
	return a.RunLab(args, "")
}
