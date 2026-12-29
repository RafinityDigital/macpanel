import { describe, expect, it } from "vitest";
import { setLang } from "../../i18n";
import { fromDatabases, fromServices, fromSites, fromTasks, PAGES, rank, score, type Item } from "./model";

const labels = (q: string, extra: Item[] = [], role = "admin") => rank([...PAGES, ...extra], q, role).map((h) => h.item.label);

describe("global search", () => {
  it("without a keyword only the main pages (no tabs or subsections)", () => {
    const l = labels("");
    expect(l).toContain("Ringkasan");
    expect(l).toContain("Worker dan cron");
    expect(l).not.toContain("Tailscale");
    expect(l).not.toContain("Cron job (terjadwal)");
  });
  it("finds tabs by name and by the terms people search for", () => {
    expect(labels("tailscale")[0]).toBe("Tailscale");
    expect(labels("vpn")).toContain("Tailscale");
    expect(labels("uninstall")).toContain("Tailscale");
    expect(labels("crontab")).toContain("Cron job (terjadwal)");
    expect(labels("bersihkan cache")[0]).toBe("Ruang disk");
    expect(labels("swap")[0]).toBe("Memori");
    expect(labels("uninstall")).toContain("Hapus MacPanel (uninstall)");
    expect(labels("favicon")).toContain("Pengaturan");
  });
  it("encrypted DNS leads to the DNS tab, panel jobs to Activity, processes to the macOS tab", () => {
    for (const q of ["doh", "dns terenkripsi", "encrypted dns"]) expect(rank(PAGES, q)[0].item.hash, q).toBe("#/sistem/dns/terenkripsi");
    expect(labels("doh")).not.toContain("Proxy");
    for (const q of ["pekerjaan", "jobs"]) expect(rank(PAGES, q).map((h) => h.item.hash), q).toContain("#/aktivitas");
    expect(rank(PAGES, "proses")[0].item.hash).toBe("#/sistem/proses");
  });
  it("the version number and license lead to the About card, what is new to the tab with the versions", () => {
    for (const q of ["nomor versi", "tentang", "lisensi", "license"]) expect(rank(PAGES, q)[0].item.hash, q).toBe("#/pengaturan/tentang");
    for (const l of ["en", "id"]) {
      setLang(l);
      for (const q of ["versi", "changelog", "catatan perubahan", "yang baru", "rilis", "release", "what's new", "whats new", "riwayat versi"]) expect(rank(PAGES, q)[0].item.hash, `${l} ${q}`).toBe("#/pembaruan/macpanel");
    }
  });
  it("password, 2FA and language lead to My profile; API token to Settings", () => {
    for (const q of ["kata sandi", "2fa", "totp", "password", "bahasa"]) expect(rank(PAGES, q)[0].item.hash, q).toBe("#/profil");
    expect(rank(PAGES, "token api")[0].item.hash).toBe("#/pengaturan");
  });
  it("the start of a label beats the inside of a label and keywords", () => {
    const hits = rank(PAGES, "sistem");
    expect(hits[0].item.label).toBe("Sistem");
    expect(score(PAGES.find((p) => p.label === "Sistem")!, "sistem")).toBeGreaterThan(score(PAGES.find((p) => p.label === "Keamanan")!, "sistem"));
  });
  it("every word must match", () => {
    expect(labels("cron jadwal")).toContain("Cron job (terjadwal)");
    expect(labels("cron zzzz")).toEqual([]);
  });
  it("case and accents are ignored; no results when nothing matches", () => {
    expect(labels("TAILSCALE")).toContain("Tailscale");
    expect(labels("xqzv")).toEqual([]);
  });
  it("admin-only pages are hidden from a viewer", () => {
    expect(labels("pengguna")).toContain("Pengguna");
    expect(labels("pengguna", [], "viewer")).not.toContain("Pengguna");
  });
  it("dynamic data: sites, services, databases, tasks, and the limit per group", () => {
    const items = [
      ...fromSites([{ name: "untung", host: "untung.lab", mode: "php", system: false, enabled: true }]),
      ...fromServices([{ id: "redis", label: "Redis", group: "Cache dan antrean", state: "running" }]),
      ...fromDatabases({ mysql: ["untung_demo"], pgsql: [] }),
      ...fromTasks("job", [{ name: "backup-malam", status: "terjadwal" }]),
    ];
    const l = rank([...PAGES, ...items], "untung");
    expect(l.map((h) => h.item.group)).toEqual(["Website", "Database"]);
    expect(rank([...PAGES, ...items], "backup").some((h) => h.item.hash === "#/tugas/job")).toBe(true);
    expect(rank(items, "redis")[0].item.hash).toBe("#/aplikasi/redis");
    const many = Array.from({ length: 30 }, (_, i) => fromSites([{ name: `x${i}`, host: `x${i}.lab`, mode: "php", system: false, enabled: true }])[0]);
    expect(rank(many, "x").length).toBe(6);
  });
  it("a guess at a typo stays within one word, and is only shown when nothing else matches", () => {
    const svc = (id: string, label: string) => ({ id, label, group: "Database", state: "running" });
    const items = fromServices([svc("mailpit", "Mailpit"), svc("mariadb", "MariaDB")]);
    expect(rank(items, "api")).toEqual([]);
    expect(rank(items, "mriadb").map((h) => h.item.label)).toEqual(["MariaDB"]);
    const site = fromSites([{ name: "mriadb", host: "mriadb.lab", mode: "php", system: false, enabled: true }]);
    expect(rank([...items, ...site], "mriadb").map((h) => h.item.label)).toEqual(["mriadb.lab"]);
  });
  it("the site type uses the translated label, not the raw server value", () => {
    const hint = (mode: string) => fromSites([{ name: "x", host: "x.lab", mode, system: false, enabled: true }])[0].hint;
    expect([hint("statis"), hint("php")]).toEqual(["Statis", "PHP"]);
    setLang("en");
    try {
      expect([hint("statis"), hint("kustom")]).toEqual(["Static", "Custom"]);
    } finally {
      setLang("id");
    }
  });
  it("the site target is encoded and cannot inject a hash", () => {
    const [it] = fromSites([{ name: "a/b c", host: "h", mode: "php", system: false, enabled: true }]);
    expect(it.hash).toBe("#/website/a%2Fb%20c");
  });
});
