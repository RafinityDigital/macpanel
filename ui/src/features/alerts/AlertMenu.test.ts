import { describe, expect, it } from "vitest";
import type { AlertItem } from "../../data";
import { filterAlerts, notifyKey, sortAlerts } from "./AlertMenu";

const a = (id: string, level: "bad" | "warn"): AlertItem => ({
  id,
  level,
  title: id,
  detail: "",
  link: "#/",
});

describe("alert menu", () => {
  it("important ones on top, the order of the server stays within a group", () => {
    expect(
      sortAlerts([
        a("w1", "warn"),
        a("b1", "bad"),
        a("w2", "warn"),
        a("b2", "bad"),
      ]).map((x) => x.id),
    ).toEqual(["b1", "b2", "w1", "w2"]);
  });
  it("tabs filter by level", () => {
    const l = [a("b", "bad"), a("w", "warn")];
    expect(filterAlerts(l, "all")).toHaveLength(2);
    expect(filterAlerts(l, "bad").map((x) => x.id)).toEqual(["b"]);
    expect(filterAlerts(l, "warn").map((x) => x.id)).toEqual(["w"]);
  });
  it("notification target: ntfy, another channel, or the panel only", () => {
    expect(notifyKey("ntfy:ntfy.sh", "x")).toEqual({
      key: "ntfy",
      x: "ntfy.sh",
    });
    expect(notifyKey("panel", "x")).toEqual({ key: "panel" });
    expect(notifyKey("telegram", "x")).toEqual({ key: "telegram" });
    expect(notifyKey("both:ntfy.sh", "x")).toEqual({ key: "both", x: "ntfy.sh" });
    expect(notifyKey(undefined, "")).toEqual({ key: "panel" });
    expect(notifyKey("other", "dikirim ke email")).toEqual({
      key: "custom",
      x: "dikirim ke email",
    });
  });
});
