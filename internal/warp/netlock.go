package warp

import (
	"sync"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// netMu: satu perubahan proxy sistem pada satu waktu. dohMu: begitu juga untuk DNS terenkripsi.
//
// Tindakan yang menyalakan atau mengubah mengambil a.Mu (satu aksi mutasi di seluruh panel) LALU kunci ini, selalu dalam urutan itu.
// Tindakan yang mematikan hanya mengambil kunci ini: pengembalian internet tidak boleh menunggu pembaruan atau pemulihan yang berjalan
// berjam-jam, tetapi tetap tidak menyela penyalaan yang sedang berlangsung. Karena itu pekerjaan lama yang tidak menyalakan proxy (mengimpor
// akun, menyegarkan langganan, memasang paket) hanya mengambil a.Mu.
func netMu(a *core.App) *sync.Mutex { return core.Local[sync.Mutex](a, "warp-net") }
func dohMu(a *core.App) *sync.Mutex { return core.Local[sync.Mutex](a, "warp-doh") }

// lockBoth mengunci keduanya dan mengembalikan pembukanya.
func lockBoth(a *core.App, n *sync.Mutex) func() {
	a.Mu.Lock()
	n.Lock()
	return func() { n.Unlock(); a.Mu.Unlock() }
}

// mutate = core.App.Mutate untuk perubahan proxy.
func mutate(a *core.App, args []string) core.Result {
	defer lockBoth(a, netMu(a))()
	defer a.MutGen.Add(1)
	return a.RunLab(args, "")
}

// turnOff menjalankan tindakan pengembalian tanpa antre di belakang pekerjaan lain.
func turnOff(a *core.App, args []string) core.Result { return release(a, netMu(a), args) }

func release(a *core.App, n *sync.Mutex, args []string) core.Result {
	n.Lock()
	defer n.Unlock()
	defer a.MutGen.Add(1)
	return a.RunLab(args, "")
}
