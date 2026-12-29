// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../i18n";

const svc = (id: string, label: string, group: string, over: object = {}) => ({ id, label, group, kind: "brew", version: "1", state: "running", installed: true, ctl: true, optional: false, desc: "", has_log: false, autostart: null, ...over });
let services: object[];
vi.mock("../api", () => ({ get: async () => ({ containers: [], sites: [] }), post: async () => ({}), getRole: () => "operator", errText: String, fmtTime: String }));
vi.mock("../data", async (orig) => ({ ...(await orig<typeof import("../data")>()), useServices: () => ({ data: { services }, error: "", loading: false, reload: async () => {} }) }));

import Apps from "./Apps";

const ask = (label: string, button: string) => {
  render(<Apps />);
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${button}\\s*${label}$`) }));
  const text = screen.getByRole("dialog").textContent ?? "";
  cleanup();
  return text;
};

describe("Stop dialog", () => {
  beforeEach(() => {
    setLang("id");
    services = [svc("mariadb", "MariaDB", "Database"), svc("kuma", "Uptime Kuma", "Monitoring", { optional: true })];
  });
  afterEach(cleanup);

  it("says that the service stays off after the Mac restarts", () => {
    expect(ask("Uptime Kuma", "Hentikan")).toContain("Uptime Kuma tetap mati, juga setelah Mac dimulai ulang, sampai Anda menekan Mulai.");
    const db = ask("MariaDB", "Hentikan");
    expect(db).toContain("Situs atau aplikasi yang memakainya tidak berfungsi selama layanan ini mati. MariaDB tetap mati, juga setelah Mac dimulai ulang");
    expect(db).not.toContain("terputus sebentar");
    setLang("en");
    expect(ask("MariaDB", "Stop")).toContain("MariaDB stays off, even after the Mac restarts, until you press Start.");
  });

  it("Docker follows its automatic start switch", () => {
    services = [svc("docker", "Docker", "Alat pengembangan", { autostart: false })];
    expect(ask("Docker", "Hentikan")).toContain("Docker tetap mati, juga setelah Mac dimulai ulang");
    services = [svc("docker", "Docker", "Alat pengembangan", { autostart: true })];
    const on = ask("Docker", "Hentikan");
    expect(on).toContain("Nyala otomatisnya aktif, jadi Docker menyala lagi setelah Mac dimulai ulang.");
    expect(on).not.toContain("tetap mati");
  });

  it("Restart promises nothing about the state after a reboot", () => {
    const text = ask("MariaDB", "Mulai ulang");
    expect(text).toContain("akan terputus sebentar");
    expect(text).not.toContain("tetap mati");
  });
});
