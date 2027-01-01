// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";

const row = { kind: "app", source: "docker", name: "scopeweaver", from: "v0.9.6", to: "v0.10.0", pinned: false, major: true, upgradable: true, target: "docker:scopeweaver", note: "major", homepage: "https://github.com/a/b/releases" };
const posts: [string, unknown][] = [];
const gets: string[] = [];
/** State of Docker as the list of services tells it; null = nothing is known. */
let docker: string | null = null;
let fail = "";
let finish: ((j: { status: string }) => Promise<void>) | undefined;
vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  get: async (u: string) => {
    gets.push(u);
    if (u === "/api/services" && docker) return { services: [{ id: "docker", installed: true, state: docker }] };
    return u === "/api/updates" ? { updates: [row, { ...row, name: "other", target: "docker:other", upgradable: false, major: false, note: "manual" }], pins: [], errors: [], checked: 0 } : {};
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); if (fail) throw new Error(fail); return { job: 1 }; },
}));
vi.mock("../jobs", async (orig) => ({ ...(await orig<typeof import("../jobs")>()), trackJob: (_: number, __: string, done?: typeof finish) => { finish = done; } }));
import Updates from "./Updates";
import { clearSharedPolls } from "../sharedPoll";

beforeEach(() => { setLang("id"); clearSharedPolls(); posts.length = gets.length = 0; docker = null; fail = ""; finish = undefined; });
const line = async (name: string) => within((await screen.findByText(name, { selector: ".up-name" })).closest("li")!);
const upgrade = { name: /^Upgrade/ };
afterEach(cleanup);

it("a Docker app is updated after the dialog has said what happens to its data", async () => {
  render(<Updates />);
  const li = (await screen.findByText("scopeweaver", { selector: ".up-name" })).closest("li")!;
  expect(within(li).getByText("v0.9.6 → v0.10.0")).toBeTruthy();
  expect(within(li).getByRole("link", { name: /Docker/ }).getAttribute("href")).toBe("#/docker");
  expect(within(screen.getByText("other", { selector: ".up-name" }).closest("li")!).queryByRole("button", { name: /Perbarui/ })).toBeNull();
  fireEvent.click(within(li).getByRole("button", { name: /scopeweaver/ }));
  const box = within(await screen.findByRole("dialog"));
  expect(box.getByText(/versi lama kembali beserta datanya/)).toBeTruthy();
  fireEvent.change(box.getByRole("textbox"), { target: { value: "docker:scopeweaver" } });
  fireEvent.click(box.getByRole("button", { name: "Upgrade" }));
  await waitFor(() => expect(posts).toEqual([["/api/updates/apply", { target: "docker:scopeweaver", confirm: "docker:scopeweaver", allow_pinned: false, allow_major: true }]]));
  expect(gets.some((u) => u.startsWith("/api/updates/plan"))).toBe(false);
});

it("while Docker is off, the row starts Docker instead of an update that fails, and the update comes back by itself", async () => {
  docker = "stopped";
  render(<Updates />);
  const row = await line("scopeweaver");
  const start = await row.findByRole("button", { name: /Nyalakan Docker/ });
  expect(row.queryByRole("button", upgrade)).toBeNull();
  expect(row.getByText(/Docker sedang mati/)).toBeTruthy();
  const other = await line("other"); // cannot be updated from here anyway
  expect(other.queryByText(/Docker sedang mati/)).toBeNull();
  expect(other.queryByRole("button")).toBeNull();
  fireEvent.click(start);
  await waitFor(() => expect(finish).toBeTruthy());
  expect(posts).toEqual([["/api/docker/power", { action: "start" }]]);
  expect((row.getByRole("button", { name: /Menyalakan/ }) as HTMLButtonElement).disabled).toBe(true);
  expect(row.getByText(/Docker sedang dinyalakan/)).toBeTruthy();
  docker = "running";
  const seen: string[] = [];
  const watch = new MutationObserver(() => seen.push(document.body.textContent ?? ""));
  watch.observe(document.body, { childList: true, subtree: true, characterData: true });
  await act(async () => finish!({ status: "ok" }));
  expect(await row.findByRole("button", upgrade)).toBeTruthy();
  watch.disconnect();
  expect(seen.some((x) => x.includes("Docker sedang mati"))).toBe(false); // not even for a moment
  expect(screen.getByText("Docker dinyalakan.")).toBeTruthy();
});

it("says why Docker did not start, and lets you try again", async () => {
  docker = "stopped";
  fail = "disk data belum terpasang";
  render(<Updates />);
  const row = await line("scopeweaver");
  fireEvent.click(await row.findByRole("button", { name: /Nyalakan Docker/ }));
  expect(await screen.findByText(/isk data belum terpasang/)).toBeTruthy();
  expect((row.getByRole("button", { name: /Nyalakan Docker/ }) as HTMLButtonElement).disabled).toBe(false);
  fail = "";
  fireEvent.click(row.getByRole("button", { name: /Nyalakan Docker/ }));
  await waitFor(() => expect(finish).toBeTruthy());
  await act(async () => finish!({ status: "gagal" }));
  expect(screen.getByText(/Docker belum berubah status/)).toBeTruthy();
  expect((row.getByRole("button", { name: /Nyalakan Docker/ }) as HTMLButtonElement).disabled).toBe(false);
});

it.each(["running", "error"])("Docker is %s: the update is offered, and the server has the last word", async (state) => {
  docker = state;
  render(<Updates />);
  const row = await line("scopeweaver");
  await waitFor(() => expect(gets).toContain("/api/services"));
  expect(await row.findByRole("button", upgrade)).toBeTruthy();
  expect(row.queryByRole("button", { name: /Nyalakan Docker/ })).toBeNull();
});
