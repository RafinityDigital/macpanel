import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { LOCALES } from "../../i18n";
import { failReason } from "../../serverText";
import { reasonText } from "./auto";

const go = readFileSync("../internal/updates/auto.go", "utf8");
const py = readFileSync("../cli/labcli/autoupdate.py", "utf8");

describe("alasan pembaruan otomatis", () => {
  it("setiap kode alasan dari server punya teks id dan en", () => {
    const block = go.slice(go.indexOf("autoReasonOK = map"), go.indexOf("autoNameRE"));
    const codes = [...block.matchAll(/"([a-z]+)": true/g)].map((m) => m[1]);
    expect(codes.length).toBeGreaterThan(20);
    for (const l of ["id", "en"]) for (const c of codes) expect(LOCALES[l].messages[`ops.au.r.${c}`], `${l} ${c}`).toBeTruthy();
  });
  it("kode yang dikirim lab dikenal Go", () => {
    const sent = [...py.matchAll(/return False, "([a-z]+)"/g)].map((m) => m[1]);
    expect(sent.length).toBeGreaterThan(8);
    for (const c of sent) expect(go, c).toContain(`"${c}": true`);
  });
  it("kode asing tidak pernah tampil mentah", () => {
    const t = (k: string) => (LOCALES.id.messages[k] as string) ?? k;
    expect(reasonText(t, "entah")).toBe("belum dikenali sebagai aman");
  });
});

describe("alasan job gagal", () => {
  it("tanpa awalan lab dan tanpa nama kode", () => {
    expect(failReason("lab: gh tidak terpasang lewat Homebrew")).toBe("gh tidak terpasang lewat Homebrew");
    expect(failReason("GAGAL: tidak ada paket yang naik. Cek: brew doctor")).toBe("tidak ada paket yang naik. Cek: brew doctor");
    expect(failReason("Error: apa pun")).toBe("Error: apa pun");
  });
});
