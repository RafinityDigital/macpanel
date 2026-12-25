import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { LOCALES } from "../../i18n";
import { failReason } from "../../serverText";
import { reasonText } from "./auto";

const go = readFileSync("../internal/updates/auto.go", "utf8");
const py = readFileSync("../cli/labcli/autoupdate.py", "utf8");

describe("automatic update reasons", () => {
  it("every reason code from the server has an id and an en text", () => {
    const block = go.slice(go.indexOf("autoReasonOK = map"), go.indexOf("autoNameRE"));
    const codes = [...block.matchAll(/"([a-z]+)": true/g)].map((m) => m[1]);
    expect(codes.length).toBeGreaterThan(20);
    for (const l of ["id", "en"]) for (const c of codes) expect(LOCALES[l].messages[`ops.au.r.${c}`], `${l} ${c}`).toBeTruthy();
  });
  it("the codes that lab sends are known to Go", () => {
    const sent = [...py.matchAll(/return False, "([a-z]+)"/g)].map((m) => m[1]);
    expect(sent.length).toBeGreaterThan(8);
    for (const c of sent) expect(go, c).toContain(`"${c}": true`);
  });
  it("an unknown code never shows raw", () => {
    const t = (k: string) => (LOCALES.id.messages[k] as string) ?? k;
    expect(reasonText(t, "entah")).toBe("belum dikenali sebagai aman");
  });
});

describe("reason of a failed job", () => {
  it("without the lab prefix and without code names", () => {
    expect(failReason("lab: gh tidak terpasang lewat Homebrew")).toBe("gh tidak terpasang lewat Homebrew");
    expect(failReason("GAGAL: tidak ada paket yang naik. Cek: brew doctor")).toBe("tidak ada paket yang naik. Cek: brew doctor");
    expect(failReason("Error: apa pun")).toBe("Error: apa pun");
  });
});
