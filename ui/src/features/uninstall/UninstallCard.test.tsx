// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";
import { ACTIONS } from "../tailscale/model";
import UninstallCard from "./UninstallCard";
import { applyCommand, LEVELS, planCommand } from "./model";

afterEach(cleanup);

describe("uninstalling MacPanel", () => {
  it("the plan never contains --apply, the run command always does", () => {
    for (const l of LEVELS) {
      expect(planCommand(l.id)).not.toContain("--apply");
      expect(applyCommand(l.id).endsWith(" --apply")).toBe(true);
    }
  });
  it("level 3 requires a backup folder outside ~/MacPanel", () => {
    expect(planCommand(3)).toContain("--backup-dir ~/Backups-macpanel");
    expect(planCommand(3)).not.toContain("MacPanel/");
    expect(planCommand(1)).not.toContain("--backup-dir");
  });
  it("only level 3 deletes data; every list is filled", () => {
    expect(LEVELS.map((l) => l.danger)).toEqual([false, false, true]);
    for (const l of LEVELS) for (const s of [l.title, l.hint, ...l.what, ...l.keeps]) expect(s).not.toMatch(/^system\.un/);
  });
  it("level 1 keeps the port blocks, level 2 says that the ports open up again", () => {
    expect(LEVELS[0].keeps.join(" ")).toMatch(/blokir port/);
    expect(LEVELS[0].what.join(" ")).not.toMatch(/blokir port/);
    expect(LEVELS[1].what.join(" ")).toMatch(/port yang diblokir terbuka lagi/);
  });
  it("the lists only name what exists on every Mac, not the apps of one installation", () => {
    for (const lang of ["id", "en"] as const) {
      setLang(lang);
      for (const l of LEVELS) expect([...l.what, ...l.keeps].join(" ")).not.toMatch(/RustDesk|Hermes/);
    }
    setLang("id");
  });
  it("level 3 names the data that is not in the final backup, because lab does not delete it", () => {
    for (const lang of ["id", "en"] as const) {
      setLang(lang);
      expect(LEVELS[2].keeps.join(" | ")).toMatch(/(database yang bukan dipasang MacPanel|databases MacPanel did not install).*~\/MacPanel/);
    }
    setLang("id");
  });
  it("level 1 says that the sites are still served; the nginx configuration is only removed at level 2", () => {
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
  it("in English the command asks for English output too", () => {
    setLang("en");
    expect(planCommand(1)).toBe("macpanel uninstall --level 1 --lang en");
    expect(applyCommand(3)).toBe("macpanel uninstall --level 3 --backup-dir ~/Backups-macpanel --lang en --apply");
    expect(ACTIONS.uninstall.plan).toBe("macpanel uninstall --level 4 --lang en");
    setLang("id");
    expect(ACTIONS.uninstall.run).toBe("macpanel uninstall --level 4 --apply");
  });
  it("one choice open at a time: the commands and the lists follow the choice", () => {
    render(<UninstallCard focus={false} />);
    const cmds = () => [...document.querySelectorAll("code")].map((c) => c.textContent);
    expect(cmds()).toEqual(["macpanel uninstall --level 1", "macpanel uninstall --level 1 --apply"]);
    expect(screen.queryByRole("status", { name: /nama mesin/ })).toBeNull();
    fireEvent.click(screen.getAllByRole("radio")[2]);
    expect(cmds()).toEqual([planCommand(3), applyCommand(3)]);
    expect(document.body.textContent).toMatch(/nama mesin/);
  });
});
