import { afterEach, describe, expect, it } from "vitest";
import { applyMe, clearMe } from "./session";
import { peekMe, setMe } from "./features/profile/avatar";
import { currentLang, setLang } from "./i18n";

afterEach(() => { clearMe(); setLang("id"); });

describe("applyMe: one path for opening the page and signing in", () => {
  it("fills in the name, display name, and avatar (regression: after sign-in the profile showed '?' until a reload)", () => {
    applyMe({ user: "alexdoe", display_name: "Alex", avatar: "icon:cat", role: "viewer", must_change: true, lang: "en" });
    expect(peekMe()).toEqual({ user: "alexdoe", display_name: "Alex", avatar: "icon:cat" });
    expect(currentLang()).toBe("en");
  });
  it("returns the role and must-change-password; the default is admin", () => {
    expect(applyMe({ user: "a", role: "viewer", must_change: true })).toEqual({ role: "viewer", mustChange: true });
    expect(applyMe({ user: "a" })).toEqual({ role: "admin", mustChange: false });
  });
  it("empty fields do not leave the name of the previous account behind", () => {
    applyMe({ user: "lama", display_name: "Lama", avatar: "icon:dog" });
    applyMe({ user: "baru" });
    expect(peekMe()).toEqual({ user: "baru", display_name: "", avatar: "" });
  });
  it("clearMe forgets the profile after signing out", () => {
    setMe({ user: "x", display_name: "X", avatar: "icon:cat" });
    clearMe();
    expect(peekMe()).toEqual({ user: "", display_name: "", avatar: "" });
  });
});
