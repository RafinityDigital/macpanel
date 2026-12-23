// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useEffect, useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { followMoved, takeQuiet } from "../route";

vi.mock("../api", async (orig) => ({ ...(await orig<object>()), get: () => new Promise(() => {}), post: async () => ({}) }));

import System from "./System";

const jumps: boolean[] = [];
/** Pengganti App: membaca hash dan mencatat apakah perpindahan dianggap perpindahan halaman (scroll + fokus). */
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

describe("tab Sistem dan alamat halaman", () => {
  beforeEach(() => { jumps.length = 0; location.hash = "#/sistem/dns"; });
  afterEach(() => { cleanup(); });

  it("klik tab mengubah alamat tanpa dianggap pindah halaman; tautan luar tetap pindah halaman", async () => {
    await new Promise((r) => setTimeout(r, 0)); // hashchange dari beforeEach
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

  it("alamat lama tetap sampai: Docker dan Uninstall pindah halaman, swap pindah tab, tanpa riwayat tambahan", () => {
    const n = history.length;
    const go = (h: string) => { history.replaceState(null, "", h); followMoved(); return location.hash; };
    expect(go("#/sistem/docker")).toBe("#/docker");
    expect(go("#/sistem/uninstall")).toBe("#/pengaturan/uninstall");
    expect(go("#/sistem/disk/swap")).toBe("#/sistem/memori/swap");
    expect(go("#/sistem/proxy/dns")).toBe("#/sistem/dns/terenkripsi");
    expect(go("#/sistem/disk")).toBe("#/sistem/disk");
    expect(history.length).toBe(n);
  });

  it("panah kanan memindahkan tab dan fokus tetap di deret tab", async () => {
    await new Promise((r) => setTimeout(r, 0));
    render(<Host />);
    on().focus();
    fireEvent.keyDown(on(), { key: "ArrowRight" });
    await waitFor(() => expect(on().id).toBe("tab-tailscale"));
    expect(document.activeElement?.id).toBe("tab-tailscale");
  });

  it("tab aktif menunjuk panel yang benar-benar ada", async () => {
    render(<Host />);
    const panel = document.getElementById(on().getAttribute("aria-controls")!);
    expect(panel?.getAttribute("role")).toBe("tabpanel");
    expect(panel?.getAttribute("aria-labelledby")).toBe(on().id);
  });

  it("bagian tak dikenal membuka tab pertama", () => {
    render(<System sub="ngawur" />);
    expect(on().id).toBe("tab-keamanan");
  });
});
