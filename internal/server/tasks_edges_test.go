package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Perintah yang hanya berisi spasi lolos pola karakter, lalu dulu membuat handler panic (koneksi putus tanpa jawaban).
func TestTaskCommandOfOnlySpacesIsRefusedNotAPanic(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for _, typ := range []string{"cmd", "php", "node", "python"} {
		for _, kind := range []string{"worker", "job"} {
			body := `{"name":"a","dir":"` + o.Home + `/Developer/proj","type":"` + typ + `","cmd":"   "}`
			if c, b := o.Post("/api/tasks/"+kind, body); c != 400 || !strings.Contains(b, "error") {
				t.Fatalf("%s %s: %d %s", kind, typ, c, b)
			}
		}
	}
	if strings.Contains(o.Calls(), "[add]") {
		t.Fatalf("lab tidak boleh dipanggil: %s", o.Calls())
	}
}

// Yang ditampilkan panel harus sama dengan yang dicetak `lab worker list`, juga untuk nama panjang dan plist yang rusak.
func TestTaskListReadsTheRowsLabPrints(t *testing.T) {
	long := strings.Repeat("a", 39) // 40 huruf persis disamarkan core.Scrub sebagai token; lihat temuan be-ops
	o := testenv.NewOpsEnv(t, `cat <<'X'
NAMA                     STATUS        PID     EXIT  JADWAL/CMD
`+long+`  jalan         4242    0     -	php artisan queue:work
rusak                    tidak dimuat  -       -     -	plist tidak terbaca
lama                     nonaktif      -       -     tiap 5m	/bin/echo x
X`)
	_, b := o.GetJSON("/api/tasks/worker")
	for _, want := range []string{`"name":"` + long + `","status":"jalan","pid":"4242"`, `"name":"rusak","status":"tidak dimuat"`, `"cmd":"plist tidak terbaca"`, `"name":"lama","status":"nonaktif"`, `"schedule":"tiap 5m"`} {
		if !strings.Contains(b, want) {
			t.Errorf("tidak ada %s di %s", want, b)
		}
	}
}
