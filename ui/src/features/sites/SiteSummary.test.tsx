// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
import type { Site } from "./types";

let sites: Site[] = [];
vi.mock("../../api", () => ({ get: async () => ({ sites }), errText: String, fmtTime: String }));
import { SiteSummary } from "./SiteSummary";
import { health } from "./types";

const site = (o: Partial<Site>): Site => ({ name: "untung", host: "untung.lab", mode: "php", target: "~/MacPanel/wwwroot/untung/public", php: "8.3", system: false, enabled: true, http: 200, ms: 84, ssl_days: 802, ...o });
afterEach(cleanup);

describe("site summary", () => {
  it("shows the real status, type, PHP, folder and certificate for the selected site only", async () => {
    sites = [site({ name: "lain", php: "8.4", target: "x" }), site({})];
    const { container } = render(<SiteSummary name="untung" />);
    await waitFor(() => expect(container.querySelector(".kv")).toBeTruthy());
    const txt = container.textContent!;
    expect(txt).toContain("200 · 84 ms");
    expect(txt).toContain("8.3");
    expect(txt).not.toContain("8.4");
    expect(txt).toContain("~/MacPanel/wwwroot/untung/public");
    expect(txt).toMatch(/802/);
  });

  it("a proxy site shows the target 127.0.0.1:port and has no PHP row", async () => {
    sites = [site({ name: "api", mode: "proxy", target: "8787", php: undefined, ssl_days: null })];
    const { container } = render(<SiteSummary name="api" />);
    await waitFor(() => expect(container.querySelector(".kv")).toBeTruthy());
    expect(container.textContent).toContain("127.0.0.1:8787");
    expect([...container.querySelectorAll("dt")].some((d) => d.textContent === "PHP")).toBe(false);
  });

  it("a site that is not in the list: shows nothing", async () => {
    sites = [site({})];
    const { container } = render(<SiteSummary name="hilang" />);
    await new Promise((r) => setTimeout(r, 30));
    expect(container.querySelector(".kv")).toBeNull();
  });
});

describe("health", () => {
  it("2xx green, 3xx neutral gray (a redirect is no proof of health, and no warning), 4xx caution, 5xx and no answer red, paused gray", () => {
    expect(health(site({ http: 200 })).tone).toBe("ok");
    expect(health(site({ http: 307 })).tone).toBe("mute");
    expect(health(site({ http: 404 })).tone).toBe("warn");
    expect(health(site({ http: 502 })).tone).toBe("bad");
    expect(health(site({ http: 0 })).tone).toBe("bad");
    expect(health(site({ enabled: false })).tone).toBe("mute");
  });
});
