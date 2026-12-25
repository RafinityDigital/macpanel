import { afterEach, describe, expect, it } from "vitest";
import { setLang } from "./i18n";
import { alertDetail, alertTitle, svcDesc } from "./serverText";

afterEach(() => setLang("id"));

describe("texts made by the server are translated through stable keys", () => {
  const a = { title: "shop.lab tidak menjawab", detail: "Pemeriksaan HTTP gagal", code: "site.down", args: { host: "shop.lab" } };
  it("id: same as the server text", () => {
    expect(alertTitle(a)).toBe("shop.lab tidak menjawab");
    expect(alertDetail(a)).toBe("Pemeriksaan HTTP gagal");
  });
  it("en: translated with arguments, and the plural follows n", () => {
    setLang("en");
    expect(alertTitle(a)).toBe("shop.lab is not responding");
    expect(alertDetail({ title: "", detail: "x", code: "ssl.soon", args: { host: "a.lab", n: 1 } })).toBe("1 day left");
    expect(alertDetail({ title: "", detail: "x", code: "ssl.soon", args: { host: "a.lab", n: 5 } })).toBe("5 days left");
  });
  it("unknown code or no code: uses the server text (never empty)", () => {
    setLang("en");
    expect(alertTitle({ title: "Judul server", detail: "d" })).toBe("Judul server");
    expect(alertTitle({ title: "Judul server", detail: "d", code: "belum.ada" })).toBe("Judul server");
    expect(svcDesc("tidak-ada", "Teks server")).toBe("Teks server");
  });
  it("the remaining disk space uses the decimals of the UI language, version numbers are not changed", () => {
    const disk = { title: "", detail: "", code: "disk.warn", args: { used: "88", free: "58.2" } };
    expect(alertDetail(disk)).toBe("88% terpakai, sisa 58,2 GB");
    expect(alertTitle({ title: "", detail: "", code: "svc.down", args: { name: "PHP-FPM 8.4", state: "stopped" } })).toContain("8.4");
    setLang("en");
    expect(alertDetail(disk)).toBe("88% used, 58.2 GB left");
  });
  it("service descriptions in en", () => {
    setLang("en");
    expect(svcDesc("nginx", "x")).toMatch(/Reverse proxy/);
  });
});
