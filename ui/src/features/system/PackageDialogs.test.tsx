// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const replies: Record<string, unknown> = {};
const posts: { u: string; b: unknown }[] = [];
vi.mock("../../api", () => ({
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    return replies[u] ?? { job: 9 };
  },
  errText: (e: unknown) => String(e),
}));
vi.mock("../../jobs", () => ({ trackJob: () => {} }));

import { AutoremoveDialog, RemovePackageDialog } from "./PackageDialogs";
import type { InvRow } from "./inventory";

const row: InvRow = { name: "bat", version: "0.27", kind: "tool", service: false, cask: false, pinned: false, on_request: true, used_by: [], used_by_count: 0, outdated: false, latest: "", desc: "", removable: true };
const plan = (over: object = {}) => ({ name: "bat", cask: false, kind: "tool", version: "0.27", eligible: true, block: "", protected_reason: "", used_by: [], size_kb: 2048, orphans: [{ name: "oniguruma", size_kb: 10 }], brewfile: ['brew "bat"'], keeps_data: false, command: "brew uninstall --formula bat", other_kind: false, ...over });

afterEach(() => {
  cleanup();
  posts.length = 0;
  for (const k of Object.keys(replies)) delete replies[k];
});

describe("RemovePackageDialog", () => {
  it("shows a preview and only sends after the name is typed", async () => {
    replies["/api/packages/remove/preview"] = plan();
    render(<RemovePackageDialog row={row} onClose={() => {}} onDone={() => {}} />);
    await screen.findByText(/oniguruma/);
    expect(screen.getByText(/brew "bat"/)).toBeTruthy();
    const btn = screen.getByRole("button", { name: /Hapus paket|Remove package/ }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText("bat"), { target: { value: "bat" } });
    expect(btn.disabled).toBe(false);
    fireEvent.click(btn);
    await waitFor(() => expect(posts.some((p) => p.u === "/api/packages/remove")).toBe(true));
    expect(posts.find((p) => p.u === "/api/packages/remove")!.b).toEqual({ name: "bat", cask: false, confirm: "bat" });
  });
  it("ineligible package: the reason shows, without a confirmation field", async () => {
    replies["/api/packages/remove/preview"] = plan({ eligible: false, block: "protected", protected_reason: "deploy" });
    render(<RemovePackageDialog row={row} onClose={() => {}} onDone={() => {}} />);
    await screen.findByText(/deploy/);
    expect(screen.queryByPlaceholderText("bat")).toBeNull();
    expect(posts.every((p) => p.u !== "/api/packages/remove")).toBe(true);
  });
});

describe("AutoremoveDialog", () => {
  it("sends the list code from the preview", async () => {
    replies["/api/packages/autoremove/preview"] = { items: [{ name: "libfoo", size_kb: 5 }], total_kb: 5, blocked: [], affected: [], expect: "abcdef012345", ok: true };
    render(<AutoremoveDialog onClose={() => {}} onDone={() => {}} />);
    await screen.findByText(/libfoo/);
    fireEvent.change(screen.getByPlaceholderText("autoremove"), { target: { value: "autoremove" } });
    fireEvent.click(screen.getByRole("button", { name: /^(Bersihkan|Clean up)$/ }));
    await waitFor(() => expect(posts.some((p) => p.u === "/api/packages/autoremove")).toBe(true));
    expect(posts.find((p) => p.u === "/api/packages/autoremove")!.b).toEqual({ confirm: "autoremove", expect: "abcdef012345" });
  });
  it("refused when a MacPanel package is in the list", async () => {
    replies["/api/packages/autoremove/preview"] = { items: [{ name: "libyaml", size_kb: 5, protected_reason: "ext" }], total_kb: 5, blocked: ["libyaml"], affected: [], expect: "abcdef012345", ok: true };
    render(<AutoremoveDialog onClose={() => {}} onDone={() => {}} />);
    await screen.findByText(/installed-on-request/);
    expect(screen.queryByPlaceholderText("autoremove")).toBeNull();
  });
});
