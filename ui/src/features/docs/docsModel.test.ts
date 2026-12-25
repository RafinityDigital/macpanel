import { describe, expect, it } from "vitest";
import { docIconKey, extractHeadings, makeSlugger, neighbors, plain, readMinutes, searchDocs, searchText, slugify } from "./docsModel";

const D = (name: string, title: string, content: string) => ({ name, title, content });

describe("docsModel", () => {
  it("slugs: accents, symbols, empty ones, and duplicates become unique, in order", () => {
    expect(slugify("Pemecahan Masalah: Docker & `lab`")).toBe("pemecahan-masalah-docker-lab");
    expect(slugify("Café déjà vu")).toBe("cafe-deja-vu");
    expect(slugify("???")).toBe("bagian");
    const s = makeSlugger();
    expect([s("PHP"), s("PHP"), s("php"), s("Lain")]).toEqual(["php", "php-2", "php-3", "lain"]);
  });
  it("headings: levels 2/3 only, code blocks are ignored, ids match the slug generator", () => {
    const md = "# Judul\n## A\ntext\n```\n## bukan judul\n```\n### B **tebal**\n#### C\n## A\n";
    expect(extractHeadings(md)).toEqual([
      { level: 2, text: "A", id: "a" },
      { level: 3, text: "B tebal", id: "b-tebal" },
      { level: 2, text: "A", id: "a-2" },
    ]);
  });
  it("plain strips inline markdown", () => {
    expect(plain("Buka **menu** `lab` [tautan](x.md) *miring*")).toBe("Buka menu lab tautan miring");
  });
  it("icon: from the file name without its number; unknown -> doc", () => {
    const k = Object.fromEntries(["01-pengenalan", "02-website", "03-database", "04-php-runtime", "05-backup", "06-aplikasi-layanan", "07-pemantauan", "08-akun-keamanan", "09-perintah-lab", "10-pemecahan-masalah", "11-api-agen", "12-docker", "13-proxy-warp", "99-lain"].map((n) => [n, docIconKey(n)]));
    expect(k).toEqual({ "01-pengenalan": "intro", "02-website": "website", "03-database": "database", "04-php-runtime": "runtime", "05-backup": "backup", "06-aplikasi-layanan": "apps", "07-pemantauan": "monitor", "08-akun-keamanan": "security", "09-perintah-lab": "cli", "10-pemecahan-masalah": "help", "11-api-agen": "api", "12-docker": "docker", "13-proxy-warp": "network", "99-lain": "doc" });
    expect(new Set(Object.values(k).slice(0, 13)).size).toBe(13); // every document has a different icon
  });
  it("search: empty -> all; titles come first; the snippet contains the word; no result -> empty", () => {
    const docs = [D("01-a", "Umum", "isi ada kata docker satu kali"), D("02-b", "Docker", "x"), D("03-c", "Lain", "docker docker docker\n```\ndocker run\n```")];
    expect(searchDocs(docs, "  ")).toHaveLength(3);
    const r = searchDocs(docs, "DOCKER");
    expect(r.map((h) => h.doc.name)).toEqual(["02-b", "03-c", "01-a"]);
    expect(r[1].count).toBe(4);
    expect(r[2].snippet?.match.toLowerCase()).toBe("docker");
    expect(r[0].snippet).toBeNull();
    expect(searchDocs(docs, "zzz")).toEqual([]);
  });
  it("neighbors: first/last/unknown", () => {
    const d = [{ name: "a" }, { name: "b" }, { name: "c" }];
    expect(neighbors(d, "a")).toEqual({ prev: null, next: { name: "b" } });
    expect(neighbors(d, "c")).toEqual({ prev: { name: "b" }, next: null });
    expect(neighbors(d, "z")).toEqual({ prev: null, next: null });
  });
  it("reading time is at least 1 minute and code does not count", () => {
    expect(readMinutes("a b c")).toBe(1);
    expect(readMinutes("kata ".repeat(600))).toBe(3);
    expect(readMinutes("```\n" + "kode ".repeat(5000) + "\n```")).toBe(1);
  });
  it("searchText strips markdown marks, table separators, and table marks", () => {
    const md = "# Judul\n## Bagian **a**\n- butir `x`\n> kutipan\n| Sumber | Biaya |\n|---|---|\n| WARP | Gratis |\n1. satu\n```sh\nlab run\n```";
    const s = searchText(md);
    expect(s).toBe("Judul Bagian a butir x kutipan Sumber · Biaya WARP · Gratis satu lab run");
    expect(s).not.toMatch(/[#|`>]|---/);
  });
  it("search snippets contain no leftover markdown", () => {
    const r = searchDocs([D("01-a", "A", "# Docker\n| Sumber | Biaya |\n|---|---|\n| Docker | ya |")], "docker");
    const sn = r[0].snippet!;
    expect(`${sn.before}${sn.match}${sn.after}`).not.toMatch(/[#|]|---/);
  });
});
