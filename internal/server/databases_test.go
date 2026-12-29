package server_test

import (
	"bytes"
	"compress/gzip"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestMariaDBEngine(t *testing.T) {
	got := core.ParseDBList("MariaDB:\n  shop\nMySQL:\n  (kosong)\nPostgreSQL:\n  dev\n  blog\n")
	if len(got["mariadb"]) != 1 || got["mariadb"][0] != "shop" {
		t.Fatalf("mariadb is wrong: %v", got)
	}
	if len(got["mysql"]) != 0 || len(got["pgsql"]) != 2 {
		t.Fatalf("mysql/pgsql is wrong: %v", got)
	}
	for _, e := range []string{"mariadb", "mysql", "pgsql"} {
		if !databases.ValidEngine(e) {
			t.Fatalf("%s should be valid", e)
		}
	}
	for _, e := range []string{"", "redis", "MariaDB", "mariadb;", "../mysql"} {
		if databases.ValidEngine(e) {
			t.Fatalf("%q should be rejected", e)
		}
	}
	if _, ok := databases.DbcfgKeys["mariadb"]["max_connections"]; !ok {
		t.Fatal("dbcfg mariadb has no keys")
	}
	if !databases.DbcfgKeys["mariadb"]["max_connections"]("150") || databases.DbcfgKeys["mariadb"]["max_connections"]("5000") {
		t.Fatal("the validation of max_connections is wrong")
	}
	if !sites.ReservedNames["mariadb"] {
		t.Fatal("the site name 'mariadb' should be reserved")
	}
}

func TestDBDumpsListFiltersToThisDatabase(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	d := databases.DumpDir(o.App)
	os.MkdirAll(d, 0o755)
	for _, f := range []string{"tokoku-mysql-20261116-100000.sql.gz", "tokoku-mysql-20261117-100000.sql.gz", "tokoku-pgsql-20261116-100000.sql.gz", "tokoku2-mysql-20261116-100000.sql.gz", "xtokoku-mysql-20261116-100000.sql.gz", "tokoku-mysql-bad.sql.gz", "tokoku-mysql-20261116-100000.sql.gz.bak"} {
		os.WriteFile(filepath.Join(d, f), []byte("x"), 0o600)
	}
	os.Symlink("/etc/passwd", filepath.Join(d, "tokoku-mysql-20261118-100000.sql.gz"))
	b := o.Do("GET", "/api/db/mysql/tokoku/dumps", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, "tokoku-mysql-20261117-100000.sql.gz") || !strings.Contains(b, "tokoku-mysql-20261116-100000.sql.gz") {
		t.Fatalf("the dump of this database should show: %s", b)
	}
	for _, bad := range []string{"pgsql", "tokoku2", "xtokoku", "-bad", ".bak", "20261118"} {
		if strings.Contains(b, bad) {
			t.Errorf("%q must not show (another database/engine, a broken name or a symlink): %s", bad, b)
		}
	}
	if strings.Index(b, "20261117") > strings.Index(b, "20261116") {
		t.Errorf("newest first: %s", b)
	}
	for _, p := range []string{"/api/db/mysql/dev/dumps", "/api/db/oracle/x/dumps", "/api/db/mysql/A/dumps"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("%s -> %d", p, w.Code)
		}
	}
}

func TestDBRestoreGuards(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	d := databases.DumpDir(o.App)
	os.MkdirAll(d, 0o755)
	good := "tokoku-mysql-20261116-100000.sql.gz"
	os.WriteFile(filepath.Join(d, good), []byte("x"), 0o600)
	os.Symlink("/etc/passwd", filepath.Join(d, "tokoku-mysql-20261118-100000.sql.gz"))
	before := o.Calls()
	body := func(f string) string { return `{"file":"` + f + `"}` }
	if c, _ := o.Post("/api/db/mysql/tokoku/restore", body(good)); c != 403 {
		t.Fatalf("should give 403 without step-up: %d", c)
	}
	o.Stepup()
	for _, f := range []string{"../db/" + good, "./" + good, good + "/", "../" + good, "/etc/passwd", "tokoku-pgsql-20261116-100000.sql.gz", "lain-mysql-20261116-100000.sql.gz", "tokoku-mysql-bad.sql.gz", good + ".bak", "x/" + good, "", "tokoku-mysql-20261118-100000.sql.gz"} {
		c, b := o.Post("/api/db/mysql/tokoku/restore", body(f))
		if c != 400 && c != 404 {
			t.Errorf("file %q -> %d %s", f, c, b)
		}
	}
	for _, p := range []string{"/api/db/mysql/dev/restore", "/api/db/mysql/postgres/restore", "/api/db/oracle/tokoku/restore"} {
		if c, _ := o.Post(p, body(good)); c != 400 {
			t.Errorf("%s should give 400: %d", p, c)
		}
	}
	if c, _ := o.Post("/api/db/mysql/tokoku/restore", `{"file":"`+good+`","x":1}`); c != 400 {
		t.Errorf("an unknown field should give 400: %d", c)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	c, b := o.Post("/api/db/mysql/tokoku/restore", body(good))
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[db][restore][tokoku][--engine][mysql][--file]["+good+"]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	o.Advance(store.StepupTTL + time.Second)
	if c, _ := o.Post("/api/db/mysql/tokoku/restore", body(good)); c != 403 {
		t.Fatalf("an expired step-up should give 403: %d", c)
	}
}

func TestDBUpload(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if w := o.Upload("/api/db/mysql/tokoku/upload", []byte("SELECT 1;")); w.Code != 403 {
		t.Fatalf("should give 403 without step-up: %d", w.Code)
	}
	o.Stepup()
	for _, p := range []string{"/api/db/mysql/dev/upload", "/api/db/oracle/tokoku/upload", "/api/db/mysql/A..B/upload", "/api/db/mysql/postgres/upload"} {
		if w := o.Upload(p, []byte("x")); w.Code != 400 {
			t.Errorf("%s -> %d", p, w.Code)
		}
	}
	if w := o.Upload("/api/db/mysql/tokoku/upload", nil); w.Code != 400 {
		t.Errorf("an empty upload should give 400: %d", w.Code)
	}
	// plain SQL -> gzipped; gzip -> stored as it is
	w := o.Upload("/api/db/mysql/tokoku/upload", []byte("CREATE TABLE t(id INT);\n"))
	if w.Code != 200 || !strings.Contains(w.Body.String(), "tokoku-mysql-") {
		t.Fatalf("%d %s", w.Code, w.Body.String())
	}
	files, _ := filepath.Glob(filepath.Join(databases.DumpDir(o.App), "tokoku-mysql-*.sql.gz"))
	if len(files) != 1 {
		t.Fatalf("files: %v", files)
	}
	f, _ := os.Open(files[0])
	zr, err := gzip.NewReader(f)
	if err != nil {
		t.Fatalf("the result should be valid gzip: %v", err)
	}
	if b, _ := io.ReadAll(zr); string(b) != "CREATE TABLE t(id INT);\n" {
		t.Fatalf("content: %q", b)
	}
	f.Close()
	if fi, _ := os.Stat(files[0]); fi.Mode().Perm() != 0o600 {
		t.Errorf("the file mode should be 0600: %v", fi.Mode())
	}
	var gzb bytes.Buffer
	zw := gzip.NewWriter(&gzb)
	zw.Write([]byte("SELECT 2;"))
	zw.Close()
	if w := o.Upload("/api/db/pgsql/tokoku/upload", gzb.Bytes()); w.Code != 200 {
		t.Fatalf("gzip: %d %s", w.Code, w.Body.String())
	}
	pg, _ := filepath.Glob(filepath.Join(databases.DumpDir(o.App), "tokoku-pgsql-*.sql.gz"))
	if len(pg) != 1 {
		t.Fatalf("pgsql: %v", pg)
	}
	if b, _ := os.ReadFile(pg[0]); !bytes.Equal(b, gzb.Bytes()) {
		t.Error("gzip should be stored as it is")
	}
	// a second upload in the same second does not overwrite
	o.Upload("/api/db/mysql/tokoku/upload", []byte("a"))
	o.Upload("/api/db/mysql/tokoku/upload", []byte("b"))
	if files, _ = filepath.Glob(filepath.Join(databases.DumpDir(o.App), "tokoku-mysql-*.sql.gz")); len(files) != 3 {
		t.Errorf("they must not overwrite each other: %v", files)
	}
	if left, _ := filepath.Glob(filepath.Join(databases.DumpDir(o.App), ".upload-*")); len(left) != 0 {
		t.Errorf("a temporary file was left behind: %v", left)
	}
}

func TestDBUploadTooBig(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	big := bytes.Repeat([]byte("A"), databases.MaxUpload+10)
	if w := o.Upload("/api/db/mysql/tokoku/upload", big); w.Code != 413 {
		t.Fatalf("should give 413: %d", w.Code)
	}
	if files, _ := filepath.Glob(filepath.Join(databases.DumpDir(o.App), "*")); len(files) != 0 {
		t.Errorf("no file must be left behind: %v", files)
	}
}

// The real `macpanel db list` format has the version number in the heading; the panel once showed an empty list because the parser knew only headings without it.
func TestParseDBListAcceptsVersionedHeaders(t *testing.T) {
	out := "MariaDB 11.8:\n  (kosong)\nMySQL 8.4:\n  untung_demo\n  untung_landlord\nPostgreSQL 17:\n  dev\n"
	got := core.ParseDBList(out)
	if len(got["mysql"]) != 2 || got["mysql"][0] != "untung_demo" || len(got["mariadb"]) != 0 || len(got["pgsql"]) != 1 {
		t.Fatalf("wrong list: %v", got)
	}
	if g := core.ParseDBList("MySQL 9.1:\n  a\nMariaDB 12.0:\n  b\n"); len(g["mysql"]) != 1 || len(g["mariadb"]) != 1 {
		t.Fatalf("other versions should be recognized without hardcoding: %v", g)
	}
}

// cli/tests/test_db_list_contract.py pins the same golden file: the output format of `macpanel db list` and the Go parser must not drift apart.
func TestParseDBListMatchesPythonGolden(t *testing.T) {
	b, err := os.ReadFile("../../cli/tests/golden/db_list.txt")
	if err != nil {
		t.Fatal(err)
	}
	got := core.ParseDBList(string(b))
	if len(got["mariadb"]) != 0 || len(got["mysql"]) != 2 || got["mysql"][1] != "untung_landlord" || len(got["pgsql"]) != 2 || got["pgsql"][1] != "tokoku" {
		t.Fatalf("the parser does not read the golden format: %v", got)
	}
}
