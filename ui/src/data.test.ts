import { describe, expect, it } from "vitest";
import { serviceView } from "./data";

describe("serviceView", () => {
  it("an optional service that is stopped = turned off on purpose, neutral", () => {
    expect(serviceView({ state: "stopped", optional: true })).toEqual({ text: "Dimatikan", tone: "mute" });
  });
  it("a core service that is stopped is still a warning", () => {
    expect(serviceView({ state: "stopped", optional: false })).toEqual({ text: "Berhenti", tone: "warn" });
  });
  it("an error stays an error even when optional; running stays ok", () => {
    expect(serviceView({ state: "error", optional: true }).tone).toBe("bad");
    expect(serviceView({ state: "running", optional: true })).toEqual({ text: "Berjalan", tone: "ok" });
  });
});
