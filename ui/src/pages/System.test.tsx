// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useEffect, useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { followMoved, takeQuiet } from "../route";

vi.mock("../api", async (orig) => ({ ...(await orig<object>()), get: () => new Promise(() => {}), post: async () => ({}) }));

import System from "./System";

const jumps: boolean[] = [];
/** Stand-in for App: reads the hash and records whether a move counts as a page change (scroll + focus). */
function Host() {
  const [sub, setSub] = useState(location.hash.split("/")[2]);
  useEffect(() => {
    const h = () => {
      setSub(location.hash.split("/")[2]);
      jumps.push(!takeQuiet());
    };
    addEventListener("hashchange", h);
    return () => removeEventListener("hashchange", h);
  }, []);
  return <System sub={sub} />;
}
const on = () => screen.getAllByRole("tab").find((x) => x.getAttribute("aria-selected") === "true")!;

describe("System tabs and the page address", () => {
  beforeEach(() => { jumps.length = 0; location.hash = "#/sistem/dns"; });
  afterEach(() => { cleanup(); });

  it("clicking a tab changes the address without counting as a page change; an outside link is still a page change", async () => {
    await new Promise((r) => setTimeout(r, 0)); // hashchange from beforeEach
    render(<Host />);
    expect(on().id).toBe("tab-dns");
    fireEvent.click(screen.getByRole("tab", { name: "Proxy" }));
    await waitFor(() => expect(on().id).toBe("tab-proxy"));
    expect(location.hash).toBe("#/sistem/proxy");
    expect(jumps).toEqual([false]);
    act(() => { location.hash = "#/sistem/memori/swap"; });
    await waitFor(() => expect(on().id).toBe("tab-memori"));
    expect(jumps).toEqual([false, true]);
  });

  it("old addresses still arrive: Docker and Uninstall change the page, swap changes the tab, without extra history", () => {
    const n = history.length;
    const go = (h: string) => { history.replaceState(null, "", h); followMoved(); return location.hash; };
    expect(go("#/sistem/docker")).toBe("#/docker");
    expect(go("#/sistem/uninstall")).toBe("#/pengaturan/uninstall");
    expect(go("#/sistem/disk/swap")).toBe("#/sistem/memori/swap");
    expect(go("#/sistem/proxy/dns")).toBe("#/sistem/dns/terenkripsi");
    expect(go("#/sistem/disk")).toBe("#/sistem/disk");
    expect(history.length).toBe(n);
  });

  it("the right arrow moves to the next tab and the focus stays in the tab row", async () => {
    await new Promise((r) => setTimeout(r, 0));
    render(<Host />);
    on().focus();
    fireEvent.keyDown(on(), { key: "ArrowRight" });
    await waitFor(() => expect(on().id).toBe("tab-tailscale"));
    expect(document.activeElement?.id).toBe("tab-tailscale");
  });

  it("the active tab points to a panel that really exists", async () => {
    render(<Host />);
    const panel = document.getElementById(on().getAttribute("aria-controls")!);
    expect(panel?.getAttribute("role")).toBe("tabpanel");
    expect(panel?.getAttribute("aria-labelledby")).toBe(on().id);
  });

  it("an unknown section opens the first tab", () => {
    render(<System sub="ngawur" />);
    expect(on().id).toBe("tab-keamanan");
  });
});
