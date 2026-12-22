import { describe, expect, it } from "vitest";
import { LOCALES } from "../../i18n";

const msgs = (l: string) => LOCALES[l].messages as Record<string, string>;

describe("teks tab Proxy", () => {
  it("pemberitahuan penjaga menyebut waktu dan nama koneksi; ambangnya sama dengan penjaga", () => {
    for (const l of ["en", "id"]) {
      expect(msgs(l)["warp.sys.autoOff"], l).toContain("{time}");
      expect(msgs(l)["warp.sys.autoOff"], l).toContain("{name}");
      expect(msgs(l)["warp.sys.guard"], l).toMatch(/45.*30.*12/);
      expect(msgs(l)["proxy.down"], l).toMatch(/45/);
    }
  });

  it("yang berlaku untuk koneksi aktif tidak menyebut WARP", () => {
    for (const l of ["en", "id"])
      for (const [k, v] of Object.entries(msgs(l)))
        if (/^(proxy\.|warp\.sys\.|warp\.ip\.(?!limits)|egress\.state\.|alert\.warp\.|audit\.act\.warp_|job\.warp_(sysproxy|app)|jobsum\.sysproxy)/.test(k)) expect(v, `${l} ${k}`).not.toMatch(/WARP/i);
  });
});
