import { describe, expect, it } from "vitest";
import { clock, lastWord, needsSetup, problem, tunActive, tunEngaged, type TunState, type TunStatus } from "./tunModel";
import { LOCALES } from "../../i18n";

const s = (state: TunState, o: Partial<TunStatus> = {}): TunStatus => ({ installed: true, state, trial: 180, outdated: false, loaded: true, ...o });

describe("tunModel", () => {
  it("the switch must be able to turn off whatever may still be running, but only some states really cover apps", () => {
    const all: TunState[] = ["absent", "off", "starting", "trial", "on", "held", "waiting", "failed", "unknown"];
    expect(all.filter((x) => tunActive(s(x)))).toEqual(["starting", "trial", "on", "held"]);
    expect(all.filter((x) => tunEngaged(s(x)))).toEqual(["starting", "trial", "on", "held", "waiting", "unknown"]);
    expect([tunActive(null), tunEngaged(undefined)]).toEqual([false, false]);
  });
  it("needs setup: missing, an old version, or not loaded", () => {
    expect([needsSetup({ installed: false, state: "absent", trial: 180 }), needsSetup(s("off", { outdated: true })), needsSetup(s("off", { loaded: false })), needsSetup(s("off"))]).toEqual([true, true, true, false]);
  });
  it("being turned off by the user is not a problem", () => {
    expect([problem(s("off", { reason: "stopped" })), problem(s("off", { reason: "timeout" })), problem(s("failed", { reason: "crash" }))]).toEqual(["", "", "crash"]);
    expect([lastWord(s("off", { reason: "stopped" })), lastWord(s("off")), lastWord(s("off", { reason: "timeout" })), lastWord(s("failed", { reason: "crash" })), lastWord(null)]).toEqual([false, false, true, true, false]);
  });
  it("jam mundur", () => {
    expect([clock(180), clock(161), clock(9), clock(0), clock(-3)]).toEqual(["3:00", "2:41", "0:09", "0:00", "0:00"]);
  });
  it("the trial length in the text is the one that is enforced", () => {
    for (const l of ["id", "en"]) expect((LOCALES[l].messages as Record<string, string>)["proxy.all.rule"]).toMatch(/3[ -]?(menit|minute)/);
  });
});
