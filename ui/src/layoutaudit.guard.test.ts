import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** Guard for scripts/layout-audit: a page that is not in its list is never measured, and nobody notices. */
const read = (f: string) => readFileSync(join(__dirname, f), "utf8");
const run = read("../scripts/layout-audit/audit_run.py");
const strings = (s: string) => [...s.matchAll(/"([a-z/]+)"/g)].map((m) => m[1]);
const siteTabs = strings(/^SITE_TABS = \[([^\]]*)\]/m.exec(run)![1]);
const pages = strings(/^PAGES = \[([\s\S]*?)^\s*$/m.exec(run)![1]);

/** The ids of the tab list that starts at `from`, up to the end of the array. */
const tabs = (f: string, from: RegExp) => {
  const s = read(f);
  const at = s.search(from);
  expect(at, f).toBeGreaterThan(-1);
  return [...s.slice(at, s.indexOf("];", at)).matchAll(/\{ id: "([a-z]+)"/g)].map((m) => m[1]);
};

describe("the layout audit opens every page", () => {
  it("every route of App.tsx", () => {
    const routes = [...read("App.tsx").matchAll(/^\s+case "([a-z]+)": return </gm)].map((m) => m[1]);
    expect(routes.length).toBeGreaterThan(15);
    const first = new Set(pages.map((p) => p.split("/")[0]));
    expect(routes.filter((r) => !first.has(r))).toEqual([]);
  });

  it("every tab of System, Backup, and Updates; the first tab is the page itself", () => {
    for (const [page, f] of [["sistem", "pages/System.tsx"], ["backup", "pages/Backups.tsx"], ["pembaruan", "pages/Updates.tsx"]] as const) {
      const ids = tabs(f, /^const TABS\b/m);
      expect(ids.length, f).toBeGreaterThan(2);
      expect(ids.filter((id, i) => !pages.includes(`${page}/${id}`) && !(i === 0 && pages.includes(page)))).toEqual([]);
    }
  });

  it("every tab of WAF and Workers, whose list is written in the page itself", () => {
    for (const [page, f] of [["waf", "pages/Waf.tsx"], ["tugas", "pages/Tasks.tsx"]] as const) {
      const ids = [.../tabs=\{\[([\s\S]*?)\]\}/.exec(read(f))![1].matchAll(/\{ id: "([a-z]+)"/g)].map((m) => m[1]);
      expect(ids.length, f).toBeGreaterThan(1);
      expect(ids.filter((id, i) => !pages.includes(`${page}/${id}`) && !(i === 0 && pages.includes(page)))).toEqual([]);
    }
  });

  it("every tab of a site", () => {
    const ids = tabs("features/sites/SiteDetail.tsx", /\{ id: "umum"/);
    expect(ids.length).toBeGreaterThan(10);
    expect([...siteTabs].sort()).toEqual([...ids].sort());
  });
});
