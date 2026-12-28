import { describe, expect, it } from "vitest";
import { LOCALES, translate } from "./index";

const { id, en } = { id: LOCALES.id.messages, en: LOCALES.en.messages };
const hits = (msgs: Record<string, string>, re: RegExp) => Object.keys(msgs).filter((k) => re.test(msgs[k].replace(/http\(s\)/g, "")));

describe("one word for one thing", () => {
  it("en: a count has a singular form instead of (s)", () => {
    expect(hits(en, /\w\(e?s\)/)).toEqual([]);
    expect(translate("en", "pub.others", { n: 1 })).toBe("1 other site is public.");
    expect(translate("en", "dev.lv.sched.recommended", { n: 2 })).toContain("2 scheduled tasks");
  });
  it("en: American spelling", () => {
    expect(hits(en, /cancell(?:ed|ing)|(?:recogn|organ|author|initial)is(?:e|ing)|behaviour|colour/i)).toEqual([]);
  });
  it("en: the account name is called what the sign-in form calls it", () => {
    expect(en["login.user"]).toBe("Username");
    expect(hits(en, /\buser names?\b/i)).toEqual([]);
  });
  it("a text that sends people to a page or a button uses its name", () => {
    expect(en["err.auth.you_using_session_use"]).toContain(en["common.logout"]);
    expect(en["ops.au.openBackup"]).toBe(`Open ${en["nav.backup"]}`);
    expect(en["lab.source.php_needed"]).toContain(`${en["nav.runtimes"]} page`);
    for (const m of [id, en]) expect(m["dev.q.tasks"]).toContain(m["nav.tasks"]);
  });
  it("a site is paused and resumed, also in the list of jobs and in the log", () => {
    for (const k of ["job.site_disable", "audit.act.site_disable"]) {
      expect(id[k]).toMatch(/jeda/i);
      expect(en[k]).toMatch(/pause/i);
    }
    for (const k of ["job.site_enable", "audit.act.site_enable"]) expect(en[k]).toMatch(/resume/i);
  });
  it("en: what the WAF turns away is refused, as on the page that the visitor sees", () => {
    for (const k of ["waf.sum.stopped", "waf.v.stopped", "dev.traffic.blocked", "dev.traffic.blocked.one"]) expect(en[k], k).toMatch(/refused/i);
  });
  it("public access and the filters of Updates are explained in words that are on the screen", () => {
    for (const m of [id, en]) {
      for (const k of ["dev.sl.desc", "pub.warnActive", "pub.intro"]) expect(m[k], k).toMatch(/Tailscale/);
      for (const k of ["ops.up.libRowSub", "ops.up.skip.majorVia"]) expect(m[k], k).not.toMatch(/\btab\b/i);
    }
  });
  it("\"tailnet\" is a word of the Tailscale documentation; texts say Tailscale or devices on your Tailscale", () => {
    // What stays is a value that has to be typed or read as it is: --allow tailnet, --tailnet, the mode of a port, tailnet_only.conf.
    const value = /tailnet_only\.conf|--(allow )?tailnet|\bmode(:| harus| must be)? tailnet\b|\btailnet mode\b/g;
    for (const m of [id, en]) expect(Object.keys(m).filter((k) => /tailnet/i.test(m[k].replace(value, "")))).toEqual([]);
  });
  it("en: a hole in a package is a security hole, and the tab says what it is about", () => {
    expect(en["ops.up.tab.vuln"]).toBe("Package security");
    expect(id["ops.up.tab.vuln"]).toBe("Celah paket");
    expect(hits(en, /(?<!security )\bholes?\b/i).filter((k) => !k.startsWith("waf."))).toEqual([]);
  });
  it("id: the activity log says kata sandi, like the rest of the panel", () => {
    expect(hits(id, /password/i).filter((k) => k.startsWith("audit.det."))).toEqual([]);
  });
  it("id: read-only has one name", () => {
    expect(["db.priv.ro", "db.users.optRo", "vol.readonly"].filter((k) => !id[k].startsWith(id["role.viewer"]))).toEqual([]);
  });
});
