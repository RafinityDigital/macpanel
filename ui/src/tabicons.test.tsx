// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render } from "@testing-library/react";
import { TabIcon } from "./tabicons";
import { SITE_FACETS } from "./features/sites/facets";

afterEach(cleanup);

describe("ikon tab", () => {
  it("id dikenal mendapat ikon 16px dekoratif; id tak dikenal hanya titik kecil", () => {
    const a = render(<TabIcon id="proxy" />).container.querySelector("svg")!;
    expect(a.getAttribute("aria-hidden")).toBe("true");
    expect(a.getAttribute("width")).toBe("16");
    const b = render(<TabIcon id="status-aneh" />).container.querySelector("svg")!;
    expect(b.getAttribute("width")).toBe("8");
  });
  it("ikon tab Sistem tidak bertabrakan: Docker bukan ikon Runtime, Aplikasi bukan ikon Semua", () => {
    const svg = (id: string) => render(<TabIcon id={id} />).container.innerHTML;
    expect(svg("docker")).not.toBe(svg("runtime"));
    expect(svg("app")).not.toBe(svg("all"));
  });
  it("setiap tab detail situs dan halaman Docker punya ikon sendiri, tidak ada yang kembar dalam satu deret", () => {
    const ids = (f: string, from: string, to: string) => {
      const s = readFileSync(join(__dirname, f), "utf8");
      const a = s.indexOf(from);
      return [...s.slice(a, s.indexOf(to, a)).matchAll(/\{ id: "([a-z]+)", label/g)].map((m) => m[1]);
    };
    for (const row of [ids("features/sites/SiteDetail.tsx", '{ id: "umum"', "];"), ids("pages/Docker.tsx", "<Tabs label", "]}")]) {
      expect(row.length).toBeGreaterThan(3);
      const svg = row.map((id) => render(<TabIcon id={id} />).container.querySelector("svg")!);
      expect(row.filter((_, i) => svg[i].getAttribute("width") !== "16")).toEqual([]);
      expect(new Set(svg.map((x) => x.innerHTML)).size).toBe(row.length);
    }
  });
  it("setiap filter situs punya ikon relevan (bukan titik)", () => {
    for (const f of SITE_FACETS) {
      const w = render(<TabIcon id={f.id} />).container.querySelector("svg")!.getAttribute("width");
      expect(w, f.id).toBe("16");
    }
  });
});
