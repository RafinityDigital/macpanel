// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render } from "@testing-library/react";
import { TabIcon } from "./tabicons";
import { SITE_FACETS } from "./features/sites/facets";

afterEach(cleanup);

describe("tab icons", () => {
  it("a known id gets a decorative 16px icon; an unknown id only a small dot", () => {
    const a = render(<TabIcon id="proxy" />).container.querySelector("svg")!;
    expect(a.getAttribute("aria-hidden")).toBe("true");
    expect(a.getAttribute("width")).toBe("16");
    const b = render(<TabIcon id="status-aneh" />).container.querySelector("svg")!;
    expect(b.getAttribute("width")).toBe("8");
  });
  it("the icons of the System tabs do not clash: Docker is not the Runtimes icon, Apps is not the All icon", () => {
    const svg = (id: string) => render(<TabIcon id={id} />).container.innerHTML;
    expect(svg("docker")).not.toBe(svg("runtime"));
    expect(svg("app")).not.toBe(svg("all"));
  });
  it("every tab of the site details and the Docker page has its own icon, no duplicates within one row", () => {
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
  it("every site filter has a relevant icon (not a dot)", () => {
    for (const f of SITE_FACETS) {
      const w = render(<TabIcon id={f.id} />).container.querySelector("svg")!.getAttribute("width");
      expect(w, f.id).toBe("16");
    }
  });
});
