// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

type D = { name: string; kind: "project" | "container"; running: number; sites: string[] };
let reply: { running: number; items: D[] } | Error = { running: 0, items: [] };
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return reply;
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));

import DockerDependents, { DEP_PAGE } from "./DockerDependents";

const mk = (n: number): D[] => Array.from({ length: n }, (_, i) => ({ name: `proj${String(i).padStart(2, "0")}`, kind: "project" as const, running: 2, sites: i % 2 ? [`s${i}.lab`] : [] }));
const rows = () => [...document.querySelectorAll(".dep-row strong")].map((e) => e.textContent);

describe("DockerDependents", () => {
  beforeEach(() => {
    reply = { running: 0, items: [] };
  });
  afterEach(cleanup);

  it("empty list: the message that there are no containers, without a list", async () => {
    render(<DockerDependents />);
    await waitFor(() => expect(screen.getByText(/Tidak ada container|No containers are running/)).toBeTruthy());
    expect(document.querySelector(".dep-list")).toBeNull();
  });

  it("shows the number, the projects, the sites that go down too, and a single page when there are few", async () => {
    reply = { running: 3, items: [{ name: "scopeweaver", kind: "project", running: 2, sites: ["scopeweaver.lab"] }, { name: "lepas", kind: "container", running: 1, sites: [] }] };
    render(<DockerDependents />);
    await waitFor(() => expect(rows()).toEqual(["scopeweaver", "lepas"]));
    expect(screen.getByText(/3 container|3 containers/)).toBeTruthy();
    expect(screen.getByText("scopeweaver.lab")).toBeTruthy();
    expect(screen.queryByRole("navigation")).toBeNull();
  });

  it("many items are split into pages: never more than DEP_PAGE rows, all of them can be reached", async () => {
    reply = { running: 24, items: mk(12) };
    render(<DockerDependents />);
    await waitFor(() => expect(rows().length).toBe(DEP_PAGE));
    expect(DEP_PAGE).toBe(5);
    expect(rows()).toEqual(["proj00", "proj01", "proj02", "proj03", "proj04"]);
    const next = () => screen.getByRole("button", { name: /Berikutnya|Next/ }) as HTMLButtonElement;
    fireEvent.click(next());
    expect(rows()).toEqual(["proj05", "proj06", "proj07", "proj08", "proj09"]);
    fireEvent.click(next());
    expect(rows()).toEqual(["proj10", "proj11"]);
    expect(next().disabled).toBe(true);
    const seen = new Set<string | null>();
    fireEvent.click(screen.getByRole("button", { name: /Sebelumnya|Previous/ }));
    fireEvent.click(screen.getByRole("button", { name: /Sebelumnya|Previous/ }));
    rows().forEach((r) => seen.add(r));
    expect(rows()[0]).toBe("proj00");
  });

  it("a failed read: a clear message, the dialog still works (does not throw)", async () => {
    reply = new Error("boom");
    render(<DockerDependents />);
    await waitFor(() => expect(screen.getByText(/tidak bisa dibaca|could not be read/)).toBeTruthy());
    expect(document.querySelector(".dep-list")).toBeNull();
  });

  it("an answer with a wrong shape counts as unreadable instead of showing undefined", async () => {
    reply = "bukan objek" as never;
    render(<DockerDependents />);
    await waitFor(() => expect(screen.getByText(/tidak bisa dibaca|could not be read/)).toBeTruthy());
    expect(document.body.textContent).not.toContain("undefined");
    cleanup();
    reply = { running: 5 } as never;
    render(<DockerDependents />);
    await waitFor(() => expect(screen.getByText(/tidak bisa dibaca|could not be read/)).toBeTruthy());
    expect(document.body.textContent).not.toContain("undefined");
  });
});
