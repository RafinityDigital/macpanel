import { describe, expect, it } from "vitest";
import { phpAtLeast, pickPreferred, sortVersions } from "./usePhpVersions";

describe("PHP versions", () => {
  it("sorted by number and without duplicates (8.10 after 8.5)", () => {
    expect(sortVersions(["8.5", "8.10", "8.2", "8.6", "8.5"])).toEqual(["8.2", "8.5", "8.6", "8.10"]);
  });
  it("perbandingan numerik", () => {
    expect(phpAtLeast("8.10", "8.3")).toBe(true);
    expect(phpAtLeast("8.2", "8.3")).toBe(false);
    expect(phpAtLeast("8.3", "8.3")).toBe(true);
    expect(phpAtLeast("9.0", "8.9")).toBe(true);
  });
});

describe("pickPreferred", () => {
  it("uses the default PHP CLI when it is installed", () => {
    expect(pickPreferred("8.3", ["8.2", "8.3", "8.6"])).toBe("8.3");
  });
  it("falls back to the newest installed version (as a number, not as text) when the default is empty or not installed", () => {
    expect(pickPreferred("", ["8.5", "8.10", "8.6"])).toBe("8.10");
    expect(pickPreferred("8.1", ["8.4", "8.6"])).toBe("8.6");
  });
  it("empty when nothing is installed yet", () => {
    expect(pickPreferred("8.3", [])).toBe("");
  });
});
