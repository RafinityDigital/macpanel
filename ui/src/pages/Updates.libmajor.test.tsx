// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const lib = (name: string, extra: Record<string, unknown>) => ({ kind: "lib", source: "homebrew", name, from: "1.0", to: "1.1", pinned: false, major: false, upgradable: false, target: name, note: "bulk", ...extra });
const UPDATES = [
  lib("fzf", { from: "0.75.0", to: "0.76.0", major: true, note: "major", skip: "major", used_by: ["mycli"], homepage: "https://github.com/junegunn/fzf" }),
  lib("libpq", { from: "18.1", to: "19.0", major: true, pinned: true, note: "major", skip: "major" }),
  lib("protobuf", { from: "36.2", to: "37.0", major: true, note: "major", skip: "major", blocked_by: ["mysql@8.4"] }),
  lib("abseil", { skip: "blocked", blocked_by: ["mysql@8.4"] }),
  lib("nss", {}),
];

let databases: string[] = [];
const posts: { url: string; body: unknown }[] = [];
const gets: string[] = [];
vi.mock("../api", () => ({
  get: async (u: string) => {
    gets.push(u);
    if (u.startsWith("/api/updates/plan")) return { target: "fzf", requested: [{ name: "fzf", from: "0.75.0", to: "0.76.0" }], dependents: [], pinned: [], restart: [], skipped: [], notes: [], databases, backup: { ok: true, loc: "", last: 1 } };
    if (u.startsWith("/api/updates")) return { updates: UPDATES, pins: ["libpq"], errors: [], checked: 0 };
    return {};
  },
  post: async (url: string, body?: unknown) => {
    posts.push({ url, body });
    return { job: 7 };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: String,
}));
const TRACKED: never[] = [];
const tracked: number[] = [];
vi.mock("../jobs", () => ({
  isActive: (s: string) => s === "antre" || s === "berjalan",
  useTrackedJobs: () => TRACKED,
  trackJob: (job: number) => {
    tracked.push(job);
  },
}));

import Updates from "./Updates";

const UPD = /^(Perbarui|Update) (\S+)$/;

async function openLibTab() {
  render(<Updates />);
  const tab = await waitFor(() => {
    // Only libraries are outdated: the tab bar is hidden, and the summary line about libraries opens the Libraries tab.
    const b = screen.getAllByRole("button").find((x) => /^(Pustaka|Libraries|Lihat pustaka|View libraries)/i.test((x.textContent ?? "").trim()));
    if (!b) throw new Error("tombol tab pustaka belum tampil");
    return b;
  });
  fireEvent.click(tab);
  await screen.findByText(/^(Dilewati|Skipped)/);
}

describe("libraries skipped because of a major version", () => {
  beforeEach(() => {
    posts.length = 0;
    gets.length = 0;
    tracked.length = 0;
  });
  afterEach(cleanup);

  it("the Update button is only on libraries skipped solely because of a major version", async () => {
    await openLibTab();
    const per = screen
      .getAllByRole("button")
      .map((b) => (b.textContent ?? "").trim().match(UPD)?.[2])
      .filter(Boolean);
    expect(per).toEqual(["fzf"]);
  });

  it("the dialog names the version, the users of the library, and the release notes, then sends allow_major", async () => {
    await openLibTab();
    const btn = screen.getAllByRole("button").find((b) => UPD.test((b.textContent ?? "").trim())) as HTMLButtonElement;
    fireEvent.click(btn);
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toContain("0.75.0 → 0.76.0");
    expect(dlg.textContent).toContain("mycli");
    const notes = within(dlg).getAllByRole("link").find((a) => a.getAttribute("href") === "https://github.com/junegunn/fzf");
    expect(notes).toBeTruthy();
    await waitFor(() => expect(gets.some((g) => g.startsWith("/api/updates/plan?target=fzf"))).toBe(true));
    fireEvent.change(within(dlg).getByRole("textbox"), { target: { value: "fzf" } });
    const confirm = Array.from(dlg.querySelectorAll("button")).find((b) => b.classList.contains("btn-danger")) as HTMLButtonElement;
    fireEvent.click(confirm);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ url: "/api/updates/apply", body: { target: "fzf", confirm: "fzf", allow_pinned: false, allow_major: true } });
    expect(tracked).toEqual([7]);
  });

  it.each([[[], /kecuali sudah ada yang lengkap dari satu jam terakhir/], [["mysql@8.4"], /Backup dibuat dulu\. Bila backup gagal/]])("the dialog says when a recent backup is enough; with a database (%s) it never is", async (names, say) => {
    databases = names;
    await openLibTab();
    fireEvent.click(screen.getAllByRole("button").find((b) => UPD.test((b.textContent ?? "").trim())) as HTMLButtonElement);
    expect(await within(await screen.findByRole("dialog")).findByText(say)).toBeTruthy();
  });
});
