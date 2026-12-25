import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

// Regression: the sign-in path used to read /api/me by itself without name/avatar, so the profile showed "?" until a reload.
// Both paths (opening the page and after sign-in) must go through applyMe, and signing out must call clearMe.
const src = readFileSync(join(__dirname, "App.tsx"), "utf8");

describe("App uses one session path", () => {
  it("opening the page and signing in both call applyMe", () => {
    expect(src.match(/applyMe\(/g)?.length).toBe(2);
    const login = src.slice(src.indexOf("<Login onDone"));
    expect(login.slice(0, login.indexOf("/>"))).toMatch(/applyMe\(r\)/);
  });
  it("the profile is no longer filled in outside applyMe", () => {
    expect(src).not.toMatch(/setLang\(|setTld\(|setRole\(/);
  });
  it("signing out and an expired session forget the profile", () => {
    expect(src.match(/clearMe\(\)/g)?.length).toBe(2);
  });
});
