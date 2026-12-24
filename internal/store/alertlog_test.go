package store

import "testing"

func TestAlertLogOpensClosesReopensAndPrunes(t *testing.T) {
	st := newTestStore(t)
	if _, err := st.DB.Exec("INSERT INTO users(id,name,pass_hash,totp_enc,created) VALUES(1,'a','x',x'00',0),(2,'b','x',x'00',0)"); err != nil {
		t.Fatal(err)
	}
	warn, bad := AlertNow{"disk", "warn", `{"title":"w"}`}, AlertNow{"disk", "bad", `{"title":"b"}`}
	st.TrackAlerts(1000, []AlertNow{warn, warn})
	if m := st.AlertMarks(1); len(m) != 1 || m["disk"].Since != 1000 || m["disk"].Read {
		t.Fatalf("baru: %+v", m)
	}
	st.ReadAlerts(1, "lain")
	if st.AlertMarks(1)["disk"].Read {
		t.Fatal("id lain tidak boleh menandai peringatan ini")
	}
	st.ReadAlerts(1, "disk")
	if !st.AlertMarks(1)["disk"].Read || st.AlertMarks(2)["disk"].Read {
		t.Fatal("tanda dibaca hanya untuk pengguna yang menandai")
	}
	st.TrackAlerts(1010, []AlertNow{bad})
	if st.AlertMarks(1)["disk"].Read {
		t.Fatal("yang memburuk harus tampil baru lagi")
	}
	st.ReadAlerts(1, "")
	st.TrackAlerts(1020, []AlertNow{warn})
	if !st.AlertMarks(1)["disk"].Read {
		t.Fatal("yang mereda tetap dibaca")
	}
	st.TrackAlerts(1100, nil)
	if h := st.AlertHistory(); len(h) != 1 || h[0].Ended != 1100 || h[0].Level != "bad" || h[0].At != 1000 {
		t.Fatalf("selesai, dengan tingkat terburuknya: %+v", h)
	}
	st.TrackAlerts(1100+AlertSame, []AlertNow{warn})
	if h := st.AlertHistory(); len(h) != 1 || h[0].Ended != 0 || !st.AlertMarks(1)["disk"].Read {
		t.Fatalf("kembali dalam 10 menit = kejadian yang sama: %+v", h)
	}
	st.TrackAlerts(2000, nil)
	st.TrackAlerts(2001+AlertSame, []AlertNow{warn})
	if len(st.AlertHistory()) != 2 || st.AlertMarks(1)["disk"].Read {
		t.Fatal("terulang sesudahnya = kejadian baru yang belum dibaca")
	}
	if n := st.ClearAlertHistory(); n != 1 || len(st.AlertHistory()) != 1 {
		t.Fatalf("hanya yang selesai yang dihapus: %d", n)
	}
	st.TrackAlerts(5000, nil)
	st.TrackAlerts(5001+AlertKeep, nil)
	if len(st.AlertHistory()) != 0 {
		t.Fatal("lebih dari 30 hari harus dibersihkan")
	}
}
