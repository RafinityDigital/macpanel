import { describe, expect, it } from "vitest";
import { keyPage, parseGitUrl, servedPath, siteNameFrom } from "./source";

describe("repository address", () => {
  it.each([
    ["https://github.com/org/toko.git", "https", "github.com", "org/toko.git"],
    ["https://git.contoh.example:8443/a/b/c", "https", "git.contoh.example", "a/b/c"],
    ["git@GitHub.com:org/toko.git", "ssh", "github.com", "org/toko.git"],
    ["git@git.contoh.example:/srv/git/toko.git", "ssh", "git.contoh.example", "srv/git/toko.git"],
  ])("%s is accepted", (url, kind, host, path) => {
    expect(parseGitUrl(url)).toEqual({ kind, host, path });
  });

  it.each(["https://orang:sandi@github.com/a/b", "https://TOKEN@github.com/a/b", "ssh://git:x@host/a", "https://github.com/a/b?token=x", "https://github.com/a/b#x", "HTTPS://u:p@github.com/a/b"])("%s carries a credential", (url) => {
    expect(parseGitUrl(url)).toEqual({ kind: "secret" });
  });

  it.each(["file:///etc", "ext::sh -c id", "-uhttps://github.com/a/b", "http://github.com/a/b", "git://github.com/a/b", "https://github.com", "https://github.com/../../etc", "https://github.com/a b", "github.com/a/b", "git@-x:a/b"])("%s is refused", (url) => {
    expect(parseGitUrl(url)).toEqual({ kind: "bad" });
  });
});

describe("site name made from a folder or repository", () => {
  it.each([
    ["org/Toko_Saya.git", "toko-saya"],
    ["org/toko.git/", "toko"],
    ["--- ", ""],
    ["org/halaman-depan-kampanye-akhir-tahun-2026", "halaman-depan-kampanye-akhir-t"],
    ["org/nama-yang-tepat-tiga-puluh-ab-cd", "nama-yang-tepat-tiga-puluh-ab"],
  ])("%s -> %s", (path, want) => {
    const got = siteNameFrom(path);
    expect(got).toBe(want);
    expect(got === "" || /^[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?$/.test(got)).toBe(true);
  });
});

it("the Deploy keys page is only linked for providers whose address we know", () => {
  expect(keyPage("github.com", "org/toko.git")).toBe("https://github.com/org/toko/settings/keys/new");
  expect(keyPage("gitlab.com", "grup/sub/toko.git")).toBe("https://gitlab.com/grup/sub/toko/-/settings/repository");
  expect(keyPage("git.contoh.example", "org/toko.git")).toBe("");
  expect(keyPage("github.com", "toko.git")).toBe("");
});

it("the served folder is joined to the project folder, and '.' means the project itself", () => {
  expect([servedPath("/srv/www/toko", "public"), servedPath("/srv/www/toko", ".")]).toEqual(["/srv/www/toko/public", "/srv/www/toko"]);
});
