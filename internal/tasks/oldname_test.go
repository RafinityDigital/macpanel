package tasks

import (
	"encoding/json"
	"slices"
	"strings"
	"testing"
)

// The words come from row() in cli/labcli/worker.py; cli/tests/test_oldname.py checks that side.
func TestTasksThatStillCallLab(t *testing.T) {
	rows := ParseTasks("NAMA   STATUS PID EXIT JADWAL/CMD\n" +
		"cek  terjadwal  -  0  every 5m\t[shell] cek.sh\tGAGAL, masih memanggil lab: baris 3, 7\n" +
		"cadang  nonaktif  -  -  every 1h\t/opt/homebrew/bin/lab backup run\tGAGAL, masih memanggil lab: perintahnya\n" +
		"bersih  terjadwal  -  0  every 5m\t[shell] bersih.sh\n")
	if len(rows) != 3 || !slices.Equal(rows[0].OldName, []int{3, 7}) || !slices.Equal(rows[1].OldName, []int{0}) || rows[2].OldName != nil {
		t.Fatalf("%+v", rows)
	}
	if rows[0].Cmd != "[shell] cek.sh" || rows[1].Cmd != "/opt/homebrew/bin/lab backup run" {
		t.Errorf("the note became part of the command: %+v", rows)
	}
	b, _ := json.Marshal(rows[2])
	if strings.Contains(string(b), "old_name") {
		t.Errorf("a task without the old name: %s", b)
	}
}
