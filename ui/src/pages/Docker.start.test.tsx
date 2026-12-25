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
import { setRole } from "../role";

const btn = (re: RegExp) => screen.getAllByRole("button").find((b) => re.test(b.textContent ?? "")) as HTMLButtonElement;

describe("Docker page while Docker is off", () => {
  beforeEach(() => { posts.length = 0; bodies.length = 0; postFail = null; release = null; running = false; });
  afterEach(cleanup);

  it("can be started directly from this page; the button is locked while that runs", async () => {
    render(<Docker />);
    await waitFor(() => expect(btn(/Start Docker|Nyalakan Docker/)).toBeTruthy());
    fireEvent.click(btn(/Start Docker|Nyalakan Docker/));
    await waitFor(() => expect(posts).toEqual(["/api/docker/power"]));
    await waitFor(() => expect(btn(/Starting|Menyalakan/).disabled).toBe(true));
    expect(btn(/Open the Apps page|Buka halaman Aplikasi/).disabled).toBe(true);
    await act(async () => release!());
  });

  it("starting fails: the error message is shown and the button is active again", async () => {
    postFail = new Error("colima gagal start");
    render(<Docker />);
    await waitFor(() => expect(btn(/Start Docker|Nyalakan Docker/)).toBeTruthy());
    fireEvent.click(btn(/Start Docker|Nyalakan Docker/));
    await waitFor(() => expect(document.body.textContent).toContain("colima gagal start"));
    expect(btn(/Start Docker|Nyalakan Docker/).disabled).toBe(false);
  });
});

describe("Docker page while Docker is running", () => {
  beforeEach(() => { posts.length = 0; bodies.length = 0; postFail = null; release = null; running = true; });
  afterEach(() => { cleanup(); setRole("admin"); });

  it("a read-only account gets no Log button on containers, because the server keeps these logs for admins", async () => {
    for (const [role, n] of [["admin", 1], ["viewer", 0]] as const) {
      setRole(role);
      render(<Docker />);
      fireEvent.click(await screen.findByRole("tab", { name: /^Container/ }));
      const row = (await screen.findAllByText("scopeweaver-1")).map((e) => e.closest("tr")).find(Boolean)!;
      expect(Array.from(row.querySelectorAll("button")).filter((b) => /^\s*Log/.test(b.textContent ?? ""))).toHaveLength(n);
      cleanup();
    }
  });

  it("Turn off asks for confirmation with the containers that will stop too, then sends the stop job", async () => {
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

