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

describe("ringkasan situs", () => {
  it("menampilkan status nyata, jenis, PHP, folder, dan sertifikat untuk situs yang dipilih saja", async () => {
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

  it("situs proxy menampilkan tujuan 127.0.0.1:port dan tidak punya baris PHP", async () => {
    sites = [site({ name: "api", mode: "proxy", target: "8787", php: undefined, ssl_days: null })];
    const { container } = render(<SiteSummary name="api" />);
    await waitFor(() => expect(container.querySelector(".kv")).toBeTruthy());
    expect(container.textContent).toContain("127.0.0.1:8787");
    expect([...container.querySelectorAll("dt")].some((d) => d.textContent === "PHP")).toBe(false);
  });

  it("situs yang tidak ada di daftar: tidak menampilkan apa pun", async () => {
    sites = [site({})];
    const { container } = render(<SiteSummary name="hilang" />);
    await new Promise((r) => setTimeout(r, 30));
    expect(container.querySelector(".kv")).toBeNull();
  });
});

describe("health", () => {
  it("2xx hijau, 3xx abu-abu netral (redirect bukan bukti sehat, dan bukan peringatan), 4xx waspada, 5xx dan tak menjawab merah, jeda abu-abu", () => {
    expect(health(site({ http: 200 })).tone).toBe("ok");
    expect(health(site({ http: 307 })).tone).toBe("mute");
    expect(health(site({ http: 404 })).tone).toBe("warn");
    expect(health(site({ http: 502 })).tone).toBe("bad");
    expect(health(site({ http: 0 })).tone).toBe("bad");
    expect(health(site({ enabled: false })).tone).toBe("mute");
  });
});
