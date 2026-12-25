import { afterEach, describe, expect, it } from "vitest";
import { applyMe, clearMe } from "./session";
import { peekMe, setMe } from "./features/profile/avatar";
import { currentLang, setLang } from "./i18n";

afterEach(() => { clearMe(); setLang("id"); });

describe("applyMe: satu jalur untuk buka halaman dan login", () => {
  it("mengisi nama, nama tampilan, dan avatar (regresi: setelah login profil tampil '?' sampai reload)", () => {
    applyMe({ user: "alexdoe", display_name: "Alex", avatar: "icon:cat", role: "viewer", must_change: true, lang: "en" });
    expect(peekMe()).toEqual({ user: "alexdoe", display_name: "Alex", avatar: "icon:cat" });
    expect(currentLang()).toBe("en");
  });
  it("mengembalikan peran dan wajib-ganti-password; bawaan admin", () => {
    expect(applyMe({ user: "a", role: "viewer", must_change: true })).toEqual({ role: "viewer", mustChange: true });
    expect(applyMe({ user: "a" })).toEqual({ role: "admin", mustChange: false });
  });
  it("field kosong tidak menyisakan nama akun sebelumnya", () => {
    applyMe({ user: "lama", display_name: "Lama", avatar: "icon:dog" });
    applyMe({ user: "baru" });
    expect(peekMe()).toEqual({ user: "baru", display_name: "", avatar: "" });
  });
  it("clearMe melupakan profil setelah keluar", () => {
    setMe({ user: "x", display_name: "X", avatar: "icon:cat" });
    clearMe();
    expect(peekMe()).toEqual({ user: "", display_name: "", avatar: "" });
  });
});
