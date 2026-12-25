import { describe, expect, it } from "vitest";
import { normalizeHost, normalizeHosts } from "./hosts";

describe("normalizeHost", () => {
  it("a full URL becomes just the host name", () => {
    expect(normalizeHost("https://dreams-qualities-jake-mark.trycloudflare.com")).toBe("dreams-qualities-jake-mark.trycloudflare.com");
    expect(normalizeHost("https://Mesin.Contoh.ts.net/login?x=1#a")).toBe("mesin.contoh.ts.net");
    expect(normalizeHost("http://a.example.com:8443/")).toBe("a.example.com");
    expect(normalizeHost("  www.contoh.lab.  ")).toBe("www.contoh.lab");
  });
  it("a plain name does not change, partial typing is not mangled", () => {
    expect(normalizeHost("www.contoh.lab")).toBe("www.contoh.lab");
    expect(normalizeHost("https:")).toBe("https:");
    expect(normalizeHost("")).toBe("");
  });
  it("nothing is smuggled in through userinfo or a path", () => {
    expect(normalizeHost("https://evil.com@good.example.com/x")).toBe("good.example.com");
    expect(normalizeHost("a.com/../b.com")).toBe("a.com");
  });
  it("many lines: empty ones are dropped", () => {
    expect(normalizeHosts("https://a.com/\n\n b.lab \n")).toEqual(["a.com", "b.lab"]);
  });
});
