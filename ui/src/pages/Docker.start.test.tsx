// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const posts: string[] = [];
let postFail: Error | null = null;
let release: (() => void) | null = null;
let running = false;
const bodies: unknown[] = [];
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/docker")
      return running
        ? { status: { installed: true, running: true, version: "28", containers: 2, running_containers: 2, images: 2 }, containers: [{ id: "a", name: "scopeweaver-1", image: "x", state: "running", status: "Up", ports: "", project: "" }, { id: "b", name: "postgres-1", image: "y", state: "running", status: "Up", ports: "", project: "" }], images: [], projects: [] }
        : { status: { installed: true, running: false, version: "", containers: 0, running_containers: 0, images: 0 }, containers: [], images: [], projects: [] };
    if (u === "/api/services") return { services: [{ id: "docker", autostart: false }] };
    return {};
  },
  post: (u: string, b?: unknown) => {
    posts.push(u);
    bodies.push(b);
    if (postFail) return Promise.reject(postFail);
    return new Promise((r) => { release = () => r({}); });
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: String,
}));
vi.mock("../jobs", () => ({ trackJob: () => {}, useTrackedJobs: () => [], isActive: () => false }));
vi.mock("../features/docker/AppCatalog", () => ({ AppCatalog: () => null }));

import Docker from "./Docker";

const btn = (re: RegExp) => screen.getAllByRole("button").find((b) => re.test(b.textContent ?? "")) as HTMLButtonElement;

describe("halaman Docker saat Docker mati", () => {
  beforeEach(() => { posts.length = 0; bodies.length = 0; postFail = null; release = null; running = false; });
  afterEach(cleanup);

  it("bisa dinyalakan langsung dari halaman ini; tombol terkunci selama berjalan", async () => {
    render(<Docker />);
    await waitFor(() => expect(btn(/Start Docker|Nyalakan Docker/)).toBeTruthy());
    fireEvent.click(btn(/Start Docker|Nyalakan Docker/));
    await waitFor(() => expect(posts).toEqual(["/api/docker/power"]));
    await waitFor(() => expect(btn(/Starting|Menyalakan/).disabled).toBe(true));
    expect(btn(/Open the Apps page|Buka halaman Aplikasi/).disabled).toBe(true);
    await act(async () => release!());
  });

  it("gagal menyalakan: pesan galat tampil dan tombol aktif lagi", async () => {
    postFail = new Error("colima gagal start");
    render(<Docker />);
    await waitFor(() => expect(btn(/Start Docker|Nyalakan Docker/)).toBeTruthy());
    fireEvent.click(btn(/Start Docker|Nyalakan Docker/));
    await waitFor(() => expect(document.body.textContent).toContain("colima gagal start"));
    expect(btn(/Start Docker|Nyalakan Docker/).disabled).toBe(false);
  });
});

describe("halaman Docker saat Docker berjalan", () => {
  beforeEach(() => { posts.length = 0; bodies.length = 0; postFail = null; release = null; running = true; });
  afterEach(cleanup);

  it("Matikan minta konfirmasi berisi container yang ikut berhenti, lalu mengirim job stop", async () => {
    render(<Docker />);
    await waitFor(() => expect(btn(/Stop Docker|Matikan Docker/)).toBeTruthy());
    fireEvent.click(btn(/Stop Docker|Matikan Docker/));
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toContain("scopeweaver-1");
    expect(dlg.textContent).toContain("postgres-1");
    expect(posts).toEqual([]);
    const confirm = Array.from(dlg.querySelectorAll("button")).find((b) => b.classList.contains("btn-danger")) as HTMLButtonElement;
    fireEvent.click(confirm);
    await waitFor(() => expect(posts).toEqual(["/api/docker/power"]));
    expect(bodies[0]).toEqual({ action: "stop" });
    await act(async () => release!());
  });
});

