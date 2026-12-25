// @vitest-environment jsdom
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";

const posts: { url: string; body: unknown }[] = [];
const LOC = {
  current: { kind: "internal", path: "~/.colima", mount: null, name: null },
  bytes: 1e9,
  running: false,
  candidates: [{ target: "/Volumes/SSD", name: "SSD", fs: "apfs", free: 5e11, ok: true, reason: "" }],
  backup: { path: "/x/cadangan", bytes: 1e9, at: null },
};
const SOURCES = { sources: [{ id: "repo-x", url: "https://example.com/org/katalog", synced: 1, apps: [], rejected: [{ file: "b.json", why: "id harus sama dengan nama berkas" }] }] };
vi.mock("../../api", () => ({
  get: async (u: string) => (u === "/api/docker/location" ? LOC : SOURCES),
  post: async (url: string, body: unknown) => { posts.push({ url, body }); return { job: 1 }; },
  errText: (e: unknown) => String(e),
}));
vi.mock("../../jobs", () => ({ trackJob: () => {}, useTrackedJobs: () => [], isActive: () => false }));
import { DataLocation } from "./DataLocation";
import { CatalogSources } from "./CatalogSources";

beforeEach(() => { posts.length = 0; setLang("en"); });
afterEach(() => { cleanup(); setLang("id"); });

const confirm = async (word: string) => {
  const dlg = await screen.findByRole("dialog");
  const go = within(dlg).getAllByRole("button").find((b) => b.className.includes("btn-danger")) as HTMLButtonElement;
  fireEvent.change(within(dlg).getByLabelText(`Type “${word}” to continue`), { target: { value: word } });
  expect(go.disabled).toBe(false);
  fireEvent.click(go);
};

describe("Docker in English", () => {
  it("moving the data location: type 'move'", async () => {
    render(<DataLocation />);
    fireEvent.click(await screen.findByRole("radio"));
    fireEvent.click(screen.getByRole("button", { name: /SSD/ }));
    await confirm("move");
    await waitFor(() => expect(posts).toEqual([{ url: "/api/docker/location/move", body: { target: "/Volumes/SSD" } }]));
  });

  it("deleting the backup: type 'delete', what is sent stays 'hapus' (required by the server)", async () => {
    render(<DataLocation />);
    await screen.findByText("/x/cadangan");
    fireEvent.click(document.querySelector<HTMLElement>(".loc-bak button")!);
    await confirm("delete");
    await waitFor(() => expect(posts).toEqual([{ url: "/api/docker/location/forget-backup", body: { confirm: "hapus" } }]));
  });

  it("the reason why an app from an outside source is refused is translated", async () => {
    render(<CatalogSources onChanged={() => {}} />);
    expect(await screen.findByText("b.json: the id must match the file name")).toBeTruthy();
  });

  it("no confirmation word is hard-coded as an Indonesian word", () => {
    const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? walk(join(d, n)) : /\.tsx$/.test(n) && !n.includes(".test.") ? [join(d, n)] : []));
    const bad: string[] = [];
    // "firewall" and "warp" are names, the same in both languages
    for (const f of walk("src")) for (const m of readFileSync(f, "utf8").matchAll(/\bword="([^"]+)"|typed\w* === "([^"]+)"/g)) if (!["firewall", "warp"].includes(m[1] ?? m[2])) bad.push(`${f}: ${m[0]}`);
    expect(bad).toEqual([]);
  });
});
