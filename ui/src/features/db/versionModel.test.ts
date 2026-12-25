import { describe, expect, it } from "vitest";
import { confirmWord, defaultPick, hasInstalledNewer, rowState, selectable, type VerRow } from "./versionModel";

const r = (version: string, o: Partial<VerRow> = {}): VerRow => ({ version, installed: false, active: false, newer: false, formula: `postgresql@${version}`, ...o });
const ROWS = [r("16"), r("17", { active: true, installed: true }), r("18", { newer: true }), r("19", { newer: true, installed: true })];

describe("database version change", () => {
  it("row status: active, older, installed, available", () => {
    expect(rowState(ROWS[1])).toBe("active");
    expect(rowState(ROWS[0])).toBe("older");
    expect(rowState(ROWS[3])).toBe("installed");
    expect(rowState(ROWS[2])).toBe("available");
  });
  it("only newer versions can be chosen; the active one and older ones cannot", () => {
    expect(ROWS.map(selectable)).toEqual([false, false, true, true]);
    expect(selectable(r("17", { active: true, newer: true }))).toBe(false);
  });
  it("initial choice = the newest version that can be chosen; null when there is none", () => {
    expect(defaultPick(ROWS)).toBe("19");
    expect(defaultPick([r("16"), r("17", { active: true })])).toBeNull();
    expect(defaultPick([])).toBeNull();
  });
  it("the server respects the numeric order; the model takes the last one in the list", () => {
    const rows = [r("9", { newer: true }), r("10", { newer: true })];
    expect(defaultPick(rows)).toBe("10");
  });
  it("a hint when a newer version is already installed", () => {
    expect(hasInstalledNewer(ROWS)).toBe(true);
    expect(hasInstalledNewer([ROWS[0], ROWS[1], ROWS[2]])).toBe(false);
  });
  it("confirmation word = the formula name from the server, empty for an unknown version", () => {
    expect(confirmWord(ROWS, "18")).toBe("postgresql@18");
    expect(confirmWord(ROWS, "99")).toBe("");
  });
});
