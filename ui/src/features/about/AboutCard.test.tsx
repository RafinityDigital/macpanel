// @vitest-environment jsdom
import { existsSync, readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

let reply: () => unknown;
vi.mock("../../api", () => ({
  get: async (u: string) => {
    if (u !== "/api/settings") throw new Error(u);
    return reply();
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));

import AboutCard, { REPO } from "./AboutCard";

let copied: string[];
beforeEach(() => {
  setLang("id");
  copied = [];
  Object.defineProperty(navigator, "clipboard", { value: { writeText: async (s: string) => { copied.push(s); } }, configurable: true });
  reply = () => ({ name: "MacPanel", version: "v0.2.0-3-g1ef14f4", commit: "1ef14f4", built: 1_798_000_000 });
});
afterEach(() => { cleanup(); setLang("id"); });

const facts = () => [...document.querySelectorAll(".kv-row")].map((r) => `${r.querySelector("dt")!.textContent}=${r.querySelector("dd")!.textContent}`);

describe("About card", () => {
  it("names the version, commit and build date, and the version can be copied into a bug report", async () => {
    render(<AboutCard focus={false} />);
    await screen.findByText("v0.2.0-3-g1ef14f4");
    expect(facts()).toEqual(["Versi=v0.2.0-3-g1ef14f4", "Commit=1ef14f4", "Dibangun=t1798000000"]);
    fireEvent.click(screen.getByRole("button", { name: /^Salin ?Versi$/ }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("Tersalin"));
    expect(copied).toEqual(["MacPanel v0.2.0-3-g1ef14f4 (commit 1ef14f4)"]);
  });

  it("built without git: the version is \"dev\" with an explanation, without empty rows for commit and date", async () => {
    reply = () => ({ name: "MacPanel", version: "dev", commit: "", built: 0 });
    render(<AboutCard focus={false} />);
    await screen.findByText(/dibangun di luar folder git/);
    expect(facts()).toEqual(["Versi=dev"]);
    fireEvent.click(screen.getByRole("button", { name: /^Salin ?Versi$/ }));
    await waitFor(() => expect(copied).toEqual(["MacPanel dev"]));
  });

  it("shows the error with a retry button when it cannot be read, not a made-up version", async () => {
    reply = () => { throw new Error("offline"); };
    render(<AboutCard focus={false} />);
    await screen.findByRole("button", { name: "Coba lagi" });
    expect(facts()).toEqual([]);
  });

  it("links to files that exist in this repo and names the right license", async () => {
    render(<AboutCard focus={false} />);
    await screen.findByText("1ef14f4");
    const out = screen.getAllByRole("link").filter((a) => a.getAttribute("target") === "_blank");
    expect(out.map((a) => a.textContent)).toEqual([expect.stringContaining("Catatan perubahan"), expect.stringContaining("Lisensi MIT")]);
    for (const a of out) {
      const [, file] = a.getAttribute("href")!.split(`${REPO}/blob/main/`);
      expect(existsSync(`../${file}`), a.getAttribute("href")!).toBe(true);
      expect(a.getAttribute("rel")).toContain("noopener");
    }
    expect(readFileSync("../LICENSE", "utf8")).toMatch(/^MIT License/);
    expect(readFileSync("../README.md", "utf8")).toContain(`git clone -b stable ${REPO}`);
    expect(screen.getByRole("link", { name: "Periksa pembaruan" }).getAttribute("href")).toBe("#/pembaruan");
    expect(screen.getByRole("link", { name: "v0.2.0-3-g1ef14f4" }).getAttribute("href")).toBe("#/pembaruan/macpanel");
  });
});
