// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import { ageText, cpuText, etimeSec, type Proc } from "./procs";

const P = (pid: number, over: Partial<Proc> = {}): Proc => ({ pid, name: `p${pid}`, cpu: 0, rss_mb: 10, etime: "10:00", killable: false, project: null, ports: [], ...over });
let procs: Proc[];
let killOut = "";
const posts: unknown[] = [];
vi.mock("../../api", () => ({
  get: async () => ({ procs, total: procs.length }),
  post: async (u: string, b: unknown) => { posts.push([u, b]); return { output: killOut }; },
  errText: String,
}));

import ProcsTab from "./ProcsTab";

const names = () => [...document.querySelectorAll("tbody th strong")].map((x) => x.textContent);
const show = async () => {
  render(<ProcsTab />);
  await waitFor(() => expect(document.querySelector(".proc-tools")).toBeTruthy());
};
const click = (name: RegExp | string) => fireEvent.click(screen.getByRole("button", { name }));

describe("tab Proses", () => {
  beforeEach(() => {
    setLang("id");
    posts.length = 0;
    killOut = "OK: node (2) dihentikan (SIGTERM)";
    procs = [
      ...Array.from({ length: 15 }, (_, i) => P(100 + i, { cpu: 1 })),
      P(1, { name: "WhatsApp", cpu: 17.7, rss_mb: 300 }),
      P(2, { name: "node", cpu: 5, rss_mb: 900, killable: true, project: "toko", ports: [3000] }),
      P(3, { name: "node", cpu: 4, rss_mb: 20, killable: true, project: "blog" }),
    ];
  });
  afterEach(cleanup);

  it("10 per page, sorted by CPU or memory, the overall number is stated", async () => {
    await show();
    expect(names().length).toBe(10);
    expect(names().slice(0, 3)).toEqual(["WhatsApp", "node", "node"]);
    expect(screen.getByRole("status").textContent).toContain("18");
    click("Memori");
    expect(names().slice(0, 2)).toEqual(["node", "WhatsApp"]);
    expect(document.body.textContent).not.toContain("dikelola sistem");
  });

  it("the reason why most rows have no Stop button is written before the table", async () => {
    await show();
    const note = screen.getByText(/hanya bisa menghentikan proses pengembangan milik Anda/);
    expect(note.compareDocumentPosition(document.querySelector("table")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("processes with the same name are told apart by folder and port, in the search too", async () => {
    await show();
    expect(screen.getByText("PID 2 · folder toko · port 3000")).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "toko" } });
    expect(names()).toEqual(["node"]);
  });

  it("the Can be stopped filter; when it is empty there is an explanation and a way back", async () => {
    await show();
    click("Bisa dihentikan (2)");
    expect(names()).toEqual(["node", "node"]);
    cleanup();
    procs = procs.map((p) => ({ ...p, killable: false }));
    await show();
    click("Bisa dihentikan (0)");
    expect(screen.getByText("Tidak ada proses yang bisa dihentikan")).toBeTruthy();
    click("Tampilkan semua proses");
    expect(names().length).toBe(10);
  });

  it("Hentikan only exists on allowed processes, and the dialog names the folder and the port", async () => {
    await show();
    expect(screen.getAllByRole("button", { name: /^Hentikan/ }).length).toBe(2);
    click(/^Hentikan.*node 2$/);
    const dlg = screen.getByRole("dialog");
    expect(dlg.textContent).toContain("PID 2 · folder toko · port 3000");
    fireEvent.change(within(dlg).getByRole("textbox"), { target: { value: "node" } });
    fireEvent.click(within(dlg).getByRole("button", { name: "Hentikan proses" }));
    await screen.findByText("node sudah berhenti.");
    expect(posts).toEqual([["/api/sys/kill", { pid: 2 }]]);
  });

  it("English: the result does not show lab output; a process that has not stopped is not reported as stopped", async () => {
    setLang("en");
    killOut = "SIGTERM terkirim ke node (2) tetapi proses belum berhenti; coba lagi nanti";
    await show();
    click(/^Stop.*node 2$/);
    const dlg = screen.getByRole("dialog");
    fireEvent.change(within(dlg).getByRole("textbox"), { target: { value: "node" } });
    fireEvent.click(dlg.querySelector(".btn-danger")!);
    const still = await screen.findByText(/node was asked to stop but is still running/);
    expect(still.closest(".alert")!.className).toContain("alert-warn"); // not successful yet, so not green
    expect(document.body.textContent).not.toContain("terkirim");
    setLang("id");
  });

  it("an empty list uses the empty state, not a table without content", async () => {
    procs = [];
    render(<ProcsTab />);
    await screen.findByText("Daftar proses tidak terbaca");
    expect(document.querySelector("table")).toBeNull();
  });

  it("numbers and running times follow the language", () => {
    expect(cpuText(17.7)).toBe("17,7%");
    expect([etimeSec("00:09"), etimeSec("10:00"), etimeSec("01:02:03"), etimeSec("2-03:00:00"), etimeSec("?")]).toEqual([9, 600, 3723, 183600, null]);
    expect([ageText("00:09"), ageText("10:00"), ageText("2-03:00:00")]).toEqual(["9 detik", "10 menit", "2 hari 3 jam"]);
    setLang("en");
    expect(cpuText(17.7)).toBe("17.7%");
    setLang("id");
  });
});
