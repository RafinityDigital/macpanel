// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { LOCALES, setLang } from "../../i18n";
import { lastLineText } from "../../jobs";
import { failReason, labOutput } from "../../serverText";

let output = "";
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async () => ({ id: 1, at: 1, started: 1, ended: 5, action: "backup_run", status: "ok", user: "admin", code: 0, size: output.length, output }),
}));
import { JobDetail } from "./JobDetail";

const BACKUP = [
  "[1/7] PostgreSQL dump",
  "  PostgreSQL belum dipasang; tidak ada yang di-dump",
  "[2/7] MySQL dan MariaDB dump",
  "peringatan: 1 berkas atau folder tidak terbaca dan TIDAK ikut backup ini:",
  "  ./toko/storage/tidak-terbaca.log",
  "==> Upgrading 2 outdated packages",
  "",
  "PERINGATAN OFFSITE: disk /Volumes/Cadangan tidak terpasang",
  "lab: situs tidak ada",
].join("\n");

afterEach(() => {
  cleanup();
  setLang("id");
  vi.unstubAllGlobals();
});

describe("job log in the UI language", () => {
  it("known lab lines are translated, keep their indentation, and the output of other tools shows as it is", () => {
    setLang("en");
    expect(labOutput(BACKUP).split("\n")).toEqual([
      "[1/7] PostgreSQL dump",
      "  PostgreSQL is not installed; nothing to dump",
      "[2/7] MySQL and MariaDB dump",
      "warning: 1 file or folder could not be read and is NOT in this backup:",
      "  ./toko/storage/tidak-terbaca.log",
      "==> Upgrading 2 outdated packages",
      "",
      "Warning: OFFSITE: disk /Volumes/Cadangan is not mounted",
      expect.stringMatching(/site/i),
    ]);
  });

  it("a reason inside a line is translated too", () => {
    setLang("en");
    expect(labOutput("  FPM 8.3: www.conf dinonaktifkan")).toBe("  FPM 8.3: www.conf turned off");
    expect(labOutput("Rencana hapus jq 1.7 (alat CLI):")).toBe("Removal plan for jq 1.7 (CLI tool):");
    expect(labOutput("catatan: kata sandi dasar dan batas IP situs sumber TIDAK ikut disalin; atur lagi di tab Akses situs toko-2")).toBe(
      "note: the basic password and IP limit of the source site is NOT copied; set it up again in the Access tab of toko-2",
    );
    expect(labOutput("Hasil brew upgrade (kode keluar 0): 2/2 paket naik")).toBe("Result of brew upgrade (exit code 0): 2/2 packages updated");
    expect(labOutput("rencana: backup -> unpin -> upgrade mysql@8.4 8.4.1 -> 8.4.2 -> pin lagi -> cek linkage -> restart layanan yang berubah")).toBe(
      "plan: backup -> unpin -> upgrade mysql@8.4 8.4.1 -> 8.4.2 -> pin again -> linkage check -> restart the services that changed",
    );
  });

  it("Indonesian: the log is exactly the original", () => {
    expect(labOutput(BACKUP)).toBe(BACKUP);
  });

  it("short words from the user's application are not mistaken for lab text", () => {
    setLang("en");
    const words = Object.entries(LOCALES.id.messages).filter(([k, v]) => /^(err|policy|lab|jobsum)\./.test(k) && !v.includes("{") && v.length < 12).map(([, v]) => v);
    expect(words.length).toBeGreaterThan(5);
    expect(words.filter((w) => labOutput(w) !== w)).toEqual([]);
  });

  it("large log: almost every pattern is filtered out without a RegExp, and the same line is not matched twice", () => {
    setLang("en");
    labOutput("pemanasan"); // the pattern index is built once
    const lines = 1000;
    const big = Array.from({ length: lines }, (_, i) => `npm http fetch GET 200 https://registry.example.com/paket-${i} ${i}ms (cache miss)`).join("\n");
    const exec = vi.spyOn(RegExp.prototype, "exec");
    labOutput(big);
    const first = exec.mock.calls.length / lines;
    exec.mockClear();
    labOutput(big); // the details of a running job reload the whole log every 2 seconds
    const again = exec.mock.calls.length;
    exec.mockRestore();
    expect(first).toBeLessThan(60); // without the filter: about 750
    expect(again).toBeLessThan(10);
  });

  it("the short progress line in the tray and the job menu is translated too", () => {
    setLang("en");
    expect(lastLineText("[2/7] MySQL dan MariaDB dump\n  PostgreSQL belum dipasang; tidak ada yang di-dump\n")).toBe("PostgreSQL is not installed; nothing to dump");
    expect(lastLineText("==> Pouring jq--1.8.bottle.tar.gz")).toBe("==> Pouring jq--1.8.bottle.tar.gz");
    setLang("id");
    expect(lastLineText("  PostgreSQL belum dipasang; tidak ada yang di-dump")).toBe("PostgreSQL belum dipasang; tidak ada yang di-dump");
  });

  it("the failure reason in the job list is translated too when it is an ordinary log line", () => {
    setLang("en");
    expect(failReason("backup lain sedang berjalan; dilewati")).toBe("another backup is running; skipped");
    expect(failReason("lab: sesuatu yang belum dikenal")).toBe("sesuatu yang belum dikenal");
    expect(failReason("pg_dumpall: error: connection failed")).toBe("pg_dumpall: error: connection failed");
    setLang("id");
    expect(failReason("backup lain sedang berjalan; dilewati")).toBe("backup lain sedang berjalan; dilewati");
  });

  it("the job details show the translation, while Copy copies the original log", async () => {
    setLang("en");
    output = BACKUP;
    const copied: string[] = [];
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { clipboard: { writeText: async (s: string) => void copied.push(s) } }));
    render(<JobDetail id={1} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByLabelText("Job output")).toBeTruthy());
    const log = screen.getByLabelText("Job output").textContent!;
    expect(log).toContain("MySQL and MariaDB dump");
    expect(log).not.toMatch(/belum dipasang|tidak ada yang/);
    fireEvent.click(screen.getByRole("button", { name: "Copy output" }));
    await waitFor(() => expect(copied).toEqual([BACKUP]));
    expect(screen.getByText(/Copy output gives the original text/)).toBeTruthy();
  });

  it("without translated lines there is no note about the original text", async () => {
    setLang("en");
    output = "==> Pouring jq--1.8.bottle.tar.gz\n";
    render(<JobDetail id={1} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByLabelText("Job output").textContent).toContain("Pouring jq"));
    expect(screen.queryByText(/original text/)).toBeNull();
  });
});
