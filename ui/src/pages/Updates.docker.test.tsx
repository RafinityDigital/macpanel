// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";

const row = { kind: "app", source: "docker", name: "scopeweaver", from: "v0.9.6", to: "v0.10.0", pinned: false, major: true, upgradable: true, target: "docker:scopeweaver", note: "major", homepage: "https://github.com/a/b/releases" };
const posts: [string, unknown][] = [];
const gets: string[] = [];
vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  get: async (u: string) => {
    gets.push(u);
    return u === "/api/updates" ? { updates: [row, { ...row, name: "other", target: "docker:other", upgradable: false, major: false, note: "manual" }], pins: [], errors: [], checked: 0 } : {};
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return { job: 1 }; },
}));
import Updates from "./Updates";

beforeEach(() => { setLang("id"); posts.length = gets.length = 0; });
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
