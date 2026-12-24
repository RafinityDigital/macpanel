// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";
import { ACTIONS } from "../tailscale/model";
import UninstallCard from "./UninstallCard";
import { applyCommand, LEVELS, planCommand } from "./model";

afterEach(cleanup);

describe("mencopot MacPanel", () => {
  it("rencana tidak pernah memuat --apply, perintah jalan selalu memuatnya", () => {
    for (const l of LEVELS) {
      expect(planCommand(l.id)).not.toContain("--apply");
      expect(applyCommand(l.id).endsWith(" --apply")).toBe(true);
    }
  });
  it("tingkat 3 wajib folder backup di luar ~/MacPanel", () => {
    expect(planCommand(3)).toContain("--backup-dir ~/Backups-macpanel");
    expect(planCommand(3)).not.toContain("MacPanel/");
    expect(planCommand(1)).not.toContain("--backup-dir");
  });
  it("hanya tingkat 3 yang menghapus data; setiap daftar terisi", () => {
    expect(LEVELS.map((l) => l.danger)).toEqual([false, false, true]);
    for (const l of LEVELS) for (const s of [l.title, l.hint, ...l.what, ...l.keeps]) expect(s).not.toMatch(/^system\.un/);
  });
  it("tingkat 1 mempertahankan blokir port, tingkat 2 menyebut bahwa portnya terbuka lagi", () => {
    expect(LEVELS[0].keeps.join(" ")).toMatch(/blokir port/);
    expect(LEVELS[0].what.join(" ")).not.toMatch(/blokir port/);
    expect(LEVELS[1].what.join(" ")).toMatch(/port yang diblokir terbuka lagi/);
  });
  it("daftarnya hanya menyebut yang ada di setiap Mac, bukan aplikasi milik satu pemasangan", () => {
    for (const lang of ["id", "en"] as const) {
      setLang(lang);
      for (const l of LEVELS) expect([...l.what, ...l.keeps].join(" ")).not.toMatch(/RustDesk|Hermes/);
    }
    setLang("id");
  });
  it("tingkat 3 menyebut data yang tidak ikut backup akhir, karena lab tidak menghapusnya", () => {
    for (const lang of ["id", "en"] as const) {
      setLang(lang);
      expect(LEVELS[2].keeps.join(" | ")).toMatch(/(database yang bukan dipasang MacPanel|databases MacPanel did not install).*~\/MacPanel/);
    }
    setLang("id");
  });
  it("tingkat 1 menyebut situs tetap dilayani; konfigurasi nginx baru dilepas di tingkat 2", () => {
    for (const lang of ["id", "en"] as const) {
      setLang(lang);
      const [one, two] = LEVELS;
      expect(one.keeps.join(" ")).toMatch(/(situs|sites).*nginx/);
      expect([one.hint, ...one.what].join(" ")).not.toMatch(/nginx/);
      expect(one.what[0]).toContain("panel.lab");
      expect(two.what.join(" ")).toMatch(/nginx.*Homebrew/);
      for (const l of LEVELS) for (const s of [...l.what, ...l.keeps]) expect(s).not.toMatch(/^system\.un/);
    }
    setLang("id");
  });
  it("dalam bahasa Inggris perintahnya meminta keluaran Inggris juga", () => {
    setLang("en");
    expect(planCommand(1)).toBe("lab uninstall --level 1 --lang en");
    expect(applyCommand(3)).toBe("lab uninstall --level 3 --backup-dir ~/Backups-macpanel --lang en --apply");
    expect(ACTIONS.uninstall.plan).toBe("lab uninstall --level 4 --lang en");
    setLang("id");
    expect(ACTIONS.uninstall.run).toBe("lab uninstall --level 4 --apply");
  });
  it("satu pilihan dibuka sekaligus: perintah dan daftarnya mengikuti pilihan", () => {
    render(<UninstallCard focus={false} />);
    const cmds = () => [...document.querySelectorAll("code")].map((c) => c.textContent);
    expect(cmds()).toEqual(["lab uninstall --level 1", "lab uninstall --level 1 --apply"]);
    expect(screen.queryByRole("status", { name: /nama mesin/ })).toBeNull();
    fireEvent.click(screen.getAllByRole("radio")[2]);
    expect(cmds()).toEqual([planCommand(3), applyCommand(3)]);
    expect(document.body.textContent).toMatch(/nama mesin/);
  });
});
