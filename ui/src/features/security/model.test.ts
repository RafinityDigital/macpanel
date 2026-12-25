import { describe, expect, it } from "vitest";
import { setLang } from "../../i18n";
import { applyBlock, changed, deviceLabel, initialPick, resultLabel, resultTone, selectedIPs, uaText, type PanelAccess, type TailDevice } from "./model";

const dev = (o: Partial<TailDevice>): TailDevice => ({ name: "x", dns: "", os: "", ips: ["100.64.0.9"], online: true, self: false, allowed: false, partial: false, client: false, ...o });
const mini = dev({ name: "mini", ips: ["100.64.0.10", "fd7a:115c:a1e0::a"], self: true, allowed: true });
const laptop = dev({ name: "laptop", ips: ["100.64.0.20"], allowed: true, client: true });
const phone = dev({ name: "phone", ips: ["100.64.0.30", "fd7a:115c:a1e0::1e"] });
const pa = (o: Partial<PanelAccess> = {}): PanelAccess => ({ mode: "devices", host: "panel.test", sha: "s", exists: true, custom: 0, devices: [mini, laptop, phone], others: [], client_ip: "100.64.0.20", client_device: "laptop", client_local: false, tailnet_error: null, backups: 0, ...o });

describe("Security page: logic", () => {
  it("the browser label does not guess parts it does not know", () => {
    expect(uaText("", "")).toBe("-");
    expect(uaText("Chrome", "")).toBe("Chrome");
    expect(uaText("", "iOS")).toBe("iOS");
    expect(uaText("Safari", "macOS")).toMatch(/Safari (di|on) macOS/);
  });
  it("the trusted device label from the server follows the panel's language", () => {
    setLang("en");
    expect(deviceLabel("Chrome di macOS")).toBe("Chrome on macOS");
    expect(deviceLabel("Browser di perangkat tidak dikenal")).toBe("Browser on unknown device");
    setLang("id");
    expect(deviceLabel("Chrome di macOS")).toBe("Chrome di macOS");
  });
  it("sign-in result: label and color", () => {
    expect(resultTone("ok")).toBe("ok");
    expect(resultTone("trusted")).toBe("ok");
    expect(resultTone("fail_totp")).toBe("warn");
    expect(resultTone("locked")).toBe("bad");
    expect(resultTone("logout")).toBe("mute");
    expect(resultLabel("")).toBe("-");
  });
  it("selected IPs: all IPs of the devices, without the Mac mini (always allowed by the server), plus other addresses that are kept", () => {
    expect(selectedIPs([mini, laptop, phone], new Set(["phone", "mini"]), ["100.100.1.1"])).toEqual(["100.64.0.30", "fd7a:115c:a1e0::1e", "100.100.1.1"]);
    expect([...initialPick([mini, laptop, phone])]).toEqual(["laptop"]);
  });
  it("lockout protection: the device in use must be checked; an empty list is refused", () => {
    expect(applyBlock(pa(), new Set(["laptop"]), [])).toBe("");
    expect(applyBlock(pa(), new Set(["phone"]), [])).toMatch(/laptop/);
    expect(applyBlock(pa(), new Set(), [])).not.toBe("");
    // From the Mac mini itself (loopback) or through the IP of the Mac mini: cannot be locked out.
    expect(applyBlock(pa({ client_local: true, client_ip: "127.0.0.1" }), new Set(["phone"]), [])).toBe("");
    expect(applyBlock(pa({ client_ip: "100.64.0.10", devices: [mini, { ...laptop, client: false }, phone] }), new Set(["phone"]), [])).toBe("");
    // Client unknown in the tailnet: only allowed when its address is kept.
    expect(applyBlock(pa({ client_ip: "100.100.1.1", devices: [mini, { ...laptop, client: false }, phone] }), new Set(["phone"]), [])).not.toBe("");
    expect(applyBlock(pa({ client_ip: "100.100.1.1", devices: [mini, { ...laptop, client: false }, phone] }), new Set(["phone"]), ["100.100.1.1"])).toBe("");
  });
  it("a change is detected from the selection, other addresses, or a device that is only partly allowed so far", () => {
    expect(changed(pa(), new Set(["laptop"]), [])).toBe(false);
    expect(changed(pa(), new Set(["laptop", "phone"]), [])).toBe(true);
    expect(changed(pa({ others: [{ ip: "100.100.1.1", comment: "" }] }), new Set(["laptop"]), [])).toBe(true);
    expect(changed(pa({ devices: [mini, laptop, { ...phone, partial: true }] }), new Set(["laptop"]), [])).toBe(true);
  });
});
