// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";

const svc = (id: string) => ({ id, label: id, group: "Web server", kind: "brew", version: "1", state: "running", installed: true, ctl: true, optional: false, desc: "", has_log: false });
const up = (name: string, kind: string, over: object = {}) => ({ kind, source: "homebrew", name, from: "1.0", to: "1.1", pinned: false, major: false, upgradable: kind !== "lib", target: name, note: "", ...over });
vi.mock("../api", () => ({
  get: async (u: string) =>
    u.startsWith("/api/services")
      ? { services: [svc("nginx"), svc("httpd")] }
      : { updates: [up("gh", "tool"), up("uv", "tool"), up("nss", "lib"), up("krb5", "lib"), up("protobuf", "lib", { major: true, skip: "major" })], pins: [], errors: [], checked: 0 },
  post: async () => ({}),
  getRole: () => "operator",
  errText: String,
  fmtTime: String,
}));

import Apps from "./Apps";
import Updates from "./Updates";

const updates = () => [...document.querySelectorAll(".up-name, .tbl-stack td:first-child")].map((x) => x.textContent);
const query = () => (screen.queryByRole("searchbox") as HTMLInputElement | null)?.value ?? "";

describe("links from System > Packages", () => {
  afterEach(cleanup);

  it("#/aplikasi/<id> gives the focus to the row of its service; without an id nothing gets the focus", async () => {
    render(<Apps sub="httpd" />);
    await waitFor(() => expect(document.activeElement?.id).toBe("app-httpd"));
    cleanup();
    render(<Apps />);
    await waitFor(() => expect(document.getElementById("app-httpd")).toBeTruthy());
    expect(document.querySelector("tr[tabindex]")).toBeNull();
  });

  it("#/pembaruan/<tool> filters the list to that package", async () => {
    render(<Updates sub="gh" />);
    await waitFor(() => expect(updates()).toEqual(["gh"]));
    expect(query()).toBe("gh");
  });

  it("#/pembaruan/<library> opens the Libraries tab", async () => {
    render(<Updates sub="nss" />);
    await waitFor(() => expect(updates()).toEqual(["nss"]));
    cleanup();
    // Skipped libraries are in the Skipped section, so the search is not filled in.
    render(<Updates sub="protobuf" />);
    await waitFor(() => expect(updates()).toEqual(["nss", "krb5"]));
    expect(screen.getAllByText("protobuf").length).toBeGreaterThan(0);
    expect(query()).toBe("");
  });

  it("a package without an update opens the normal list", async () => {
    render(<Updates sub="tidak-ada" />);
    await waitFor(() => expect(updates()).toContain("uv"));
    expect(query()).toBe("");
  });
});
