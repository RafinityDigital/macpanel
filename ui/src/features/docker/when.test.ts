// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { setLang } from "../../i18n";
import { dockerAgo, dockerStatus } from "./when";

afterEach(() => setLang("id"));

describe("waktu dan status dari Docker CLI", () => {
  it.each([
    ["Up 5 days (healthy)", "Menyala 5 hari, sehat", "Up 5 days, healthy"],
    ["Up About an hour", "Menyala 1 jam", "Up 1 hour"],
    ["Up 3 seconds (health: starting)", "Menyala 3 detik, kesehatan sedang diperiksa", "Up 3 seconds, health check starting"],
    ["Up 2 weeks (Paused)", "Menyala 2 minggu, dijeda", "Up 2 weeks, paused"],
    ["Exited (1) 3 days ago", "3 hari yang lalu, kode keluar 1", "3 days ago, exit code 1"],
    ["Exited (137) About a minute ago", "1 menit yang lalu, kode keluar 137", "1 minute ago, exit code 137"],
    ["Restarting (2) 5 seconds ago", "Mencoba menyala lagi 5 detik yang lalu (kode 2)", "Restarting 5 seconds ago (code 2)"],
    ["Created", "Belum pernah dijalankan", "Never started"],
  ])("%s", (raw, id, en) => {
    setLang("id");
    expect(dockerStatus(raw)).toBe(id);
    setLang("en");
    expect(dockerStatus(raw)).toBe(en);
  });

  it("umur image; bentuk yang tidak dikenal tampil apa adanya, tidak pernah hilang", () => {
    setLang("id");
    expect(dockerAgo("3 weeks ago")).toBe("3 minggu yang lalu");
    expect(dockerAgo("Less than a second ago")).toBe("1 detik yang lalu");
    expect(dockerAgo("N/A")).toBe("N/A");
    for (const s of ["Dead", "Removal In Progress", "Up 5 days (custom)", "Up sebentar", ""]) expect(dockerStatus(s)).toBe(s);
  });
});
