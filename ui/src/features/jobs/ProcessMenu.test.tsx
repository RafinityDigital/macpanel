// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { LOCALES } from "../../i18n";

const rows = (o: Record<number, string>) =>
  Object.entries(o).map(([id, status]) => ({ id: Number(id), at: 1000 + Number(id), started: 1000 + Number(id), ended: status === "berjalan" || status === "antre" ? 0 : 1010 + Number(id), action: `deploy s${id}`, status, user: "u", code: 0, size: 0 }));

let recent = rows({ 1: "ok", 2: "gagal", 3: "timeout", 4: "terputus", 5: "ok" });
let active = rows({});
vi.mock("../../api", () => ({
  get: async (p: string) => (p.startsWith("/api/jobs/active") ? { jobs: active, now: 2000 } : { jobs: recent }),
  fmtTime: (n: number) => `T${n}`,
  errText: (e: unknown) => String(e),
}));

import ProcessMenu from "./ProcessMenu";

describe("ProcessMenu", () => {
  beforeEach(() => {
    recent = rows({ 1: "ok", 2: "gagal", 3: "timeout", 4: "terputus", 5: "ok" });
    active = rows({});
  });
  afterEach(cleanup);

  const openMenu = async () => {
    fireEvent.click(screen.getByRole("button", { name: /^(Pekerjaan|Jobs)/ }));
    await waitFor(() => expect(screen.getByRole("tablist")).toBeTruthy());
  };
  const names = () => screen.queryAllByRole("button").filter((b) => b.className.includes("proc-row")).map((b) => b.querySelector(".proc-name")?.textContent);

  it("tab menyaring per status dan terputus ikut Gagal", async () => {
    render(<ProcessMenu />);
    await openMenu();
    await waitFor(() => expect(names().length).toBe(5));
    fireEvent.click(screen.getByRole("tab", { name: /Gagal|Failed/ }));
    expect(names().sort()).toEqual(["Deploy s2", "Deploy s4"].sort());
    fireEvent.click(screen.getByRole("tab", { name: /Waktu habis/ }));
    expect(names()).toEqual(["Deploy s3"]);
    fireEvent.click(screen.getByRole("tab", { name: /Berjalan|Running/ }));
    expect(names()).toEqual([]);
    expect(document.querySelector(".proc-empty")).toBeTruthy();
  });

  it("jumlah di tiap tab sama dengan isinya", async () => {
    render(<ProcessMenu />);
    await openMenu();
    await waitFor(() => expect(names().length).toBe(5));
    const counts = Object.fromEntries(screen.getAllByRole("tab").map((t) => [t.id, t.querySelector(".ftab-n")?.textContent]));
    expect(counts).toEqual({ "ptab-all": "5", "ptab-berjalan": "0", "ptab-antre": "0", "ptab-selesai": "2", "ptab-gagal": "2", "ptab-timeout": "1" });
  });

  it("bila ada yang berjalan, tab Berjalan dibuka lebih dulu; job aktif ikut walau tidak di riwayat terbaru", async () => {
    active = rows({ 99: "berjalan", 98: "antre" });
    render(<ProcessMenu />);
    await openMenu();
    await waitFor(() => expect(screen.getByRole("tab", { name: /Berjalan|Running/ }).getAttribute("aria-selected")).toBe("true"));
    expect(names()).toEqual(["Deploy s99"]);
    fireEvent.click(screen.getByRole("tab", { name: /Antre|Queued/ }));
    expect(names()).toEqual(["Deploy s98"]);
  });

  it("Escape menutup popover dan mengembalikan fokus ke tombol", async () => {
    render(<ProcessMenu />);
    await openMenu();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("tablist")).toBeNull();
    expect(document.activeElement?.className).toContain("proc-btn");
  });

  it("memilih tab sebelum data pertama tiba tidak ditimpa tab otomatis", async () => {
    active = rows({ 99: "berjalan" });
    render(<ProcessMenu />);
    await openMenu();
    fireEvent.click(screen.getByRole("tab", { name: /Selesai|Done/ }));
    await waitFor(() => expect(names().length).toBeGreaterThanOrEqual(0));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.getByRole("tab", { name: /Selesai|Done/ }).getAttribute("aria-selected")).toBe("true");
  });

  it("panah kanan memindahkan tab aktif dan fokus", async () => {
    render(<ProcessMenu />);
    await openMenu();
    const first = screen.getByRole("tab", { name: /Semua|All/ });
    fireEvent.keyDown(first, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: /Berjalan|Running/ }).getAttribute("aria-selected")).toBe("true");
    expect(first.getAttribute("tabindex")).toBe("-1");
  });

  it("pekerjaan panel tidak pernah disebut proses; proses hanya untuk proses macOS", () => {
    for (const l of Object.values(LOCALES)) {
      const about = Object.entries(l.messages).filter(([k]) => /^(proc\.|tray\.|ops\.(act|job|del|hist)\.|empty\.jobs\.|err\.jobs\.|audit\.act\.job_|dev\.docker\.powerFail)/.test(k));
      expect(about.length).toBeGreaterThan(60);
      for (const [k, v] of about) expect(v, k).not.toMatch(/\b(proses(nya)?|process(es)?)\b/i);
      expect(l.messages["system.tab.proc"]).toMatch(/^(Proses|Processes)$/);
    }
  });

  it("pembungkus .proc adalah flex, jika tidak tombol Pekerjaan lebih pendek dari tetangganya di header", () => {
    const css = readFileSync("src/styles.css", "utf8");
    const rule = /^\.proc\s*\{([^}]*)\}/m.exec(css);
    expect(rule, ".proc harus punya aturan CSS").toBeTruthy();
    expect(rule![1]).toMatch(/display:\s*flex/);
    // .top-actions memakai align-items bawaan (stretch); jangan diganti center karena tombol akan berbeda tinggi
    const top = /^\.top-actions\s*\{([^}]*)\}/m.exec(css)![1];
    expect(top).not.toMatch(/align-items:\s*(center|flex-start|flex-end)/);
  });
});
