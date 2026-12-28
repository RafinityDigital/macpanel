import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

/** Guard for the phone layout (iPhone Safari, 320–430 px). Reads the CSS/TSX sources directly: vitest empties imported CSS. */
const src = (f: string) => readFileSync(join(__dirname, f), "utf8");
const css = { styles: src("styles.css"), skins: src("skins.css") };

type Rule = { sel: string; body: string; at: string[] };

/** Splits CSS into style rules with the @media/@supports around them (enough for the CSS of this project: no strings that contain braces). */
function rules(text: string): Rule[] {
  const s = text.replace(/\/\*[\s\S]*?\*\//g, "");
  const out: Rule[] = [];
  const walk = (from: number, to: number, at: string[]) => {
    let i = from;
    while (i < to) {
      const open = s.indexOf("{", i);
      if (open === -1 || open >= to) return;
      let depth = 0;
      let end = open;
      for (; end < to; end++) {
        if (s[end] === "{") depth++;
        else if (s[end] === "}" && --depth === 0) break;
      }
      const pre = s.slice(i, open).replace(/^[\s;]+/, "").trim();
      if (/^@(media|supports|container|layer)\b/.test(pre)) walk(open + 1, end, [...at, pre]);
      else if (!pre.startsWith("@")) out.push({ sel: pre, body: s.slice(open + 1, end), at });
      i = end + 1;
    }
  };
  walk(0, s.length, []);
  return out;
}

const inHover = (r: Rule) => r.at.some((a) => /\(hover:\s*hover\)/.test(a));
const stickyHover = (text: string) => rules(text).filter((r) => r.sel.includes(":hover") && !inHover(r)).map((r) => r.sel);

describe("phone layout", () => {
  it("the CSS rule splitter recognizes :hover outside and inside @media (hover: hover)", () => {
    expect(stickyHover("a:hover{color:red} @media (hover: hover) and (pointer: fine) { b:hover{color:red} } @media (max-width: 9px) { c:hover{x:y} }")).toEqual(["a:hover", "c:hover"]);
  });

  it("every :hover is wrapped in @media (hover: hover): on iOS a tap = a sticky hover (the first table row stays gray)", () => {
    expect(stickyHover(css.styles)).toEqual([]);
    expect(stickyHover(css.skins)).toEqual([]);
    // makes sure that the scanner really sees hover rules (and does not pass because it found nothing)
    expect(rules(css.styles).filter((r) => r.sel.includes(":hover")).length).toBeGreaterThan(20);
  });

  it("data-label labels always use the UI font (var(--font)) and do not take mono from their cell", () => {
    const lbl = rules(css.styles).filter((r) => /content:\s*attr\(data-label\)/.test(r.body));
    expect(lbl.length).toBeGreaterThanOrEqual(3);
    for (const r of lbl) expect(r.body, r.sel).toMatch(/font(-family)?:[^;]*var\(--font\)/);
  });

  it("stacked tables line up with the card content: no widened desktop highlight on phones, labels in the left column, actions without a label", () => {
    // The width of .main decides, not the window: on a tablet the sidebar takes most of the space.
    const m = rules(css.styles).filter((r) => r.at.some((a) => /^@container main \(max-width:\s*720px\)/.test(a)));
    const one = (sel: string) => m.find((r) => r.sel === sel)?.body ?? "";
    expect(one(".tbl.tbl-stack")).toMatch(/margin-inline:\s*0/);
    expect(one(".tbl.tbl-stack")).toMatch(/width:\s*100%/);
    expect(one(".tbl-stack td[data-label]::before")).toMatch(/position:\s*absolute/);
    expect(one(".tbl-stack td:is(.cell-end, .cell-act)::before")).toMatch(/content:\s*none/);
    const svc = rules(css.styles).find((r) => r.sel === ".tbl.svc-table" && r.at.some((a) => /max-width:\s*1279px/.test(a)));
    expect(svc?.body).toMatch(/margin-inline:\s*0/);
  });

  it("tabs are as tall as a touch target in every style: no skin sets a fixed height that overrides the 44 px rule", () => {
    const tab = [...rules(css.styles), ...rules(css.skins)].filter((r) => r.sel.split(",").some((s) => /\.tab$/.test(s.trim())) && /min-height/.test(r.body));
    expect(tab.length).toBeGreaterThan(1);
    // 44 px on touch screens and on phones, and the variable --ctl is also 44 px on both
    for (const q of [/pointer:\s*coarse/, /max-width:\s*760px/]) {
      const touch = rules(css.styles).filter((r) => r.at.some((a) => q.test(a)));
      expect(touch.some((r) => /\.tab(,|$)/.test(r.sel) && /min-height:\s*44px/.test(r.body)), String(q)).toBe(true);
      expect(touch.some((r) => r.sel === ":root" && /--ctl:\s*44px/.test(r.body)), String(q)).toBe(true);
    }
    for (const r of rules(css.skins).filter((x) => /\.tab$/.test(x.sel))) expect(r.body, r.sel).not.toMatch(/min-height:\s*(?!44px)\d+px/);
  });

  it("the search field and its summary follow the width of .main (used to wrap to one letter per line at 768 px)", () => {
    const two = rules(css.styles).filter((r) => r.sel === ".list-tools" && /420px/.test(r.body));
    expect(two.length).toBe(1);
    expect(two[0].at.join()).toMatch(/^@container main \(min-width/);
  });

  it("the top bar fits in 320 px: the theme button moves to the profile menu below 375 px", () => {
    const narrow = rules(css.styles).filter((r) => r.at.some((a) => /max-width:\s*374/.test(a)));
    expect(narrow.find((r) => r.sel === ".top-actions .theme-btn")?.body).toMatch(/display:\s*none/);
    expect(narrow.find((r) => r.sel === ".pmenu-theme")?.body).toMatch(/display:\s*flex/);
    expect(src("App.tsx")).toMatch(/className="btn theme-btn"/);
    expect(src("features/profile/ProfileMenu.tsx")).toMatch(/pmenu-theme/);
  });

  it("fields are at least 16 px on touch screens (Safari does not zoom the page on focus)", () => {
    const coarse = rules(css.styles).filter((r) => r.at.some((a) => /pointer:\s*coarse/.test(a)) && /font-size:\s*16px/.test(r.body));
    const sels = coarse.flatMap((r) => r.sel.split(",").map((x) => x.trim()));
    for (const need of ["input", "select", "textarea", "input.mono", ".search-box input", ".langsel-box select"]) expect(sels, need).toContain(need);
  });

  it("links and checkboxes that stand on their own are 44 px on every touch screen, also on a tablet wider than 760 px", () => {
    const coarse = rules(css.styles).filter((r) => r.at.length === 1 && /^@media \(pointer:\s*coarse\)$/.test(r.at[0]) && /min-height:\s*44px/.test(r.body));
    const sels = coarse.flatMap((r) => r.sel.split(",").map((x) => x.trim()));
    for (const need of [".row-link", ".rowhit", ".proc-head > a", '.side a[href^="#/"]', ".side-collapse", ".alert-link"]) expect(sels, need).toContain(need);
  });

  it("statistics at 320 px: the chips of a request stay inside the card, and the dates under the columns do not run into each other", () => {
    const all = rules(css.styles);
    expect(all.find((r) => r.sel === ".an-req > :last-child")?.body).not.toMatch(/flex:\s*none/);
    const narrow = all.filter((r) => r.at.some((a) => /^@container main \(max-width:\s*340px\)/.test(a)));
    const hide = narrow.filter((r) => /\.cols-x$/.test(r.sel) && /visibility:\s*hidden/.test(r.body)).map((r) => r.sel);
    // only a chart of exactly seven columns: with 30 or 90 days the dates that are left would be half gone
    expect(hide).toEqual([".cols li:first-child:nth-last-child(7) ~ li:nth-child(even) .cols-x"]);
    // 90 days = 13 weeks (internal/traffic/report.go): the last date stays inside the card
    expect(all.find((r) => r.sel === ".cols li:nth-child(13):last-child .cols-x")?.body).toMatch(/align-self:\s*flex-end/);
    expect(all.find((r) => r.sel === ".cols li:first-child:nth-last-child(13) ~ li:nth-child(11) .cols-x")?.body).toMatch(/visibility:\s*hidden/);
  });

  it("the iOS safe area and the dialog height follow the screen", () => {
    expect(src("../index.html")).toMatch(/viewport-fit=cover/);
    expect(css.styles).toMatch(/env\(safe-area-inset-top/);
    // desktop/tablet and phones each: the dialog is limited to the visible screen height
    expect(rules(css.styles).find((r) => r.sel === ".modal" && r.at.length === 0 && /max-height:[^;]*100dvh/.test(r.body))).toBeTruthy();
    expect(rules(css.styles).find((r) => r.sel === ".modal" && r.at.some((a) => /max-width:\s*760px/.test(a)) && /max-height:[^;]*100dvh/.test(r.body))).toBeTruthy();
    expect(rules(css.styles).find((r) => r.sel === ".modal-body" && /overflow-y:\s*auto/.test(r.body))).toBeTruthy();
  });
  it("stacked tables do not use a row highlight (their rows have no side padding, the highlight would stick to the text)", () => {
    const all = rules(css.styles);
    const width = (r: Rule) => r.at.map((a) => /max-width:\s*(\d+)/.exec(a)?.[1]).find(Boolean);
    // a rule that turns table rows into block/flex/grid on a narrow screen = a stacked table
    const stacked = all.filter((r) => width(r) && /(^|[\s,])[^,]*\btr\b[^,]*$/.test(r.sel) && !r.sel.includes(":") && /display:\s*(block|flex|grid)/.test(r.body));
    expect(stacked.length).toBeGreaterThan(0);
    const off = all.filter((r) => inHover(r) && r.sel.includes("tr:hover") && /background:\s*none/.test(r.body));
    const missing = stacked.flatMap((r) => {
      const cls = /\.([a-z][\w-]*)/.exec(r.sel.split(",").find((x) => /\btr\b/.test(x)) ?? "")?.[1];
      if (!cls) return [];
      const ok = off.some((o) => o.sel.includes(cls) && Number(width(o) ?? 0) >= Number(width(r)));
      return ok ? [] : [`${cls} (max-width ${width(r)})`];
    });
    expect(missing).toEqual([]);
  });
});
