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
		t.Fatalf("new: %+v", m)
	}
	st.ReadAlerts(1, "lain")
	if st.AlertMarks(1)["disk"].Read {
		t.Fatal("another id must not mark this alert")
	}
	st.ReadAlerts(1, "disk")
	if !st.AlertMarks(1)["disk"].Read || st.AlertMarks(2)["disk"].Read {
		t.Fatal("the read mark should only apply to the user who set it")
	}
	st.TrackAlerts(1010, []AlertNow{bad})
	if st.AlertMarks(1)["disk"].Read {
		t.Fatal("an alert that gets worse should show up as new again")
	}
	st.ReadAlerts(1, "")
	st.TrackAlerts(1020, []AlertNow{warn})
	if !st.AlertMarks(1)["disk"].Read {
		t.Fatal("an alert that eases off should stay read")
	}
	st.TrackAlerts(1100, nil)
	if h := st.AlertHistory(); len(h) != 1 || h[0].Ended != 1100 || h[0].Level != "bad" || h[0].At != 1000 {
		t.Fatalf("should have ended, with its worst level: %+v", h)
	}
	st.TrackAlerts(1100+AlertSame, []AlertNow{warn})
	if h := st.AlertHistory(); len(h) != 1 || h[0].Ended != 0 || !st.AlertMarks(1)["disk"].Read {
		t.Fatalf("back within 10 minutes = the same event: %+v", h)
	}
	st.TrackAlerts(2000, nil)
	st.TrackAlerts(2001+AlertSame, []AlertNow{warn})
	if len(st.AlertHistory()) != 2 || st.AlertMarks(1)["disk"].Read {
		t.Fatal("again after that = a new event that has not been read")
	}
	if n := st.ClearAlertHistory(); n != 1 || len(st.AlertHistory()) != 1 {
		t.Fatalf("only ended events should be deleted: %d", n)
	}
	st.TrackAlerts(5000, nil)
	st.TrackAlerts(5001+AlertKeep, nil)
	if len(st.AlertHistory()) != 0 {
		t.Fatal("events older than 30 days should be cleaned up")
	}
}
