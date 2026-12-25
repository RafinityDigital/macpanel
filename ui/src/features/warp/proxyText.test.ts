import { describe, expect, it } from "vitest";
import { LOCALES } from "../../i18n";

const msgs = (l: string) => LOCALES[l].messages as Record<string, string>;

describe("texts of the Proxy tab", () => {
  it("the guard notice names the time and the connection; its threshold is the same as in the guard", () => {
    for (const l of ["en", "id"]) {
      expect(msgs(l)["warp.sys.autoOff"], l).toContain("{time}");
      expect(msgs(l)["warp.sys.autoOff"], l).toContain("{name}");
      expect(msgs(l)["warp.sys.guard"], l).toMatch(/45.*30.*12/);
      expect(msgs(l)["proxy.down"], l).toMatch(/45/);
    }
  });

  it("no text claims to know the home IP: only the IP with and without a proxy is measured", () => {
    for (const l of ["en", "id"])
      for (const [k, v] of Object.entries(msgs(l)))
        if (/^(proxy|warp|egress|alert\.(warp|tun)|err\.tun)\./.test(k)) expect(v, `${l} ${k}`).not.toMatch(/IP rumah|home IP|IP asli|real IP|OpenClash/i);
  });

  it("what applies to the active connection does not mention WARP", () => {
    for (const l of ["en", "id"])
      for (const [k, v] of Object.entries(msgs(l)))
        if (/^(proxy\.|warp\.sys\.|warp\.ip\.(?!limits)|egress\.state\.|alert\.warp\.|audit\.act\.warp_(app|sysproxy|strict)|job\.warp_(sysproxy|app)|jobsum\.sysproxy)/.test(k)) expect(v, `${l} ${k}`).not.toMatch(k === "proxy.all.warpMode" ? /^$/ : /WARP/i);
  });
});
