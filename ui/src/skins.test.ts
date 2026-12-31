/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ACCENTS, accentTokens, contrast, DEFAULT_SKIN, isHex, luminance, mix, readableOn, SKINS, type Mode } from "./skins";

// Read directly from disk: vitest empties imported CSS.
const read = (n: string) => readFileSync(new URL(n, import.meta.url), "utf8");
const skinsCss = read("./skins.css");
const baseCss = read("./styles.css");

/** The contents of the first `selector { ... }` block as a map of tokens. */
function tokens(css: string, selector: string): Record<string, string> {
  const i = css.indexOf(selector + " {");
  if (i < 0) throw new Error("blok tidak ada: " + selector);
  const body = css.slice(css.indexOf("{", i) + 1, css.indexOf("}", i));
  const out: Record<string, string> = {};
  for (const m of body.matchAll(/--([a-z0-9-]+):\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}
const skinTokens = (id: string, mode: Mode) => tokens(skinsCss, `html[data-skin="${id}"][data-theme="${mode}"]`);
const baseTokens = (mode: Mode) => tokens(baseCss, `html[data-theme="${mode}"]`);

describe("color math", () => {
  it("contrast is 21 for black on white and 1 for the same color", () => {
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 1);
    expect(contrast("#777777", "#777777")).toBeCloseTo(1, 5);
    expect(luminance("#ffffff")).toBeCloseTo(1, 5);
  });
  it("mix", () => {
    expect(mix("#000000", "#ffffff", 0.5)).toBe("#808080");
    expect(mix("#102030", "#102030", 0.7)).toBe("#102030");
  });
  it("isHex accepts only #rrggbb", () => {
    expect(isHex("#c2410c")).toBe(true);
    for (const v of ["c2410c", "#fff", "#gggggg", "#c2410c0", "", null, 5, "javascript:1"]) expect(isHex(v)).toBe(false);
  });
});

describe("accent colors always have safe contrast", () => {
  // deterministic pseudo-random: does not depend on Math.random
  const rnd = (() => {
    let s = 1234567;
    return () => {
      s = (s * 1664525 + 1013904223) % 4294967296;
      return s;
    };
  })();
  const colors = [...ACCENTS.map((a) => a.hex), "#000000", "#ffffff", "#777777", "#808080", "#ff0000", "#00ff00", "#0000ff", "#fff200", ...Array.from({ length: 250 }, () => "#" + (rnd() & 0xffffff).toString(16).padStart(6, "0"))];
  for (const skin of SKINS) {
    for (const mode of ["light", "dark"] as Mode[]) {
      it(`${skin.id}/${mode}: accent text >= 4.5 on every background, and text on an accent button >= 4.5`, () => {
        const { bg, surface } = skin.preview[mode];
        for (const c of colors) {
          const t = accentTokens(c, bg, surface, mode === "dark");
          for (const back of [bg, surface, t.tint]) expect(contrast(t.primary, back), `${c} primary di ${back}`).toBeGreaterThanOrEqual(4.5);
          expect(contrast(t.onAccent, t.accent), `${c} on-accent`).toBeGreaterThanOrEqual(4.5);
          expect(contrast(t.onAccent, mix(t.accent, t.hoverMix, 0.12)), `${c} disorot`).toBeGreaterThanOrEqual(4.5);
        }
      });
    }
  }
  it("the marker of the current tab or page uses --primary, which follows the background, not --accent, which is kept exactly as chosen (lime was 1.1:1 on white)", () => {
    const bad = skinsCss.split("\n").filter((l) => /(\.f?tab|\.side a)\.on/.test(l) && /(border-bottom-color:|inset)[^;]*var\(--accent\)/.test(l));
    expect(bad).toEqual([]);
    const weak: string[] = [];
    for (const s of SKINS)
      for (const mode of ["light", "dark"] as Mode[]) {
        const k = skinTokens(s.id, mode);
        for (const c of [null, ...ACCENTS.map((a) => a.hex)]) {
          const mark = c ? accentTokens(c, k.bg, k.surface, mode === "dark").primary : k.primary;
          for (const back of [k.bg, k.surface, k.raised]) if (contrast(mark, back) < 3) weak.push(`${s.id}/${mode} ${c ?? "bawaan"} di ${back} ${contrast(mark, back).toFixed(2)}`);
        }
      }
    expect(weak).toEqual([]);
  });
  it("a color that is already safe is not changed", () => {
    expect(readableOn("#111111", ["#ffffff"], false)).toBe("#111111");
  });
  it("an unsafe color is changed according to the mode (lightened in dark, darkened in light)", () => {
    const light = readableOn("#c6f432", ["#ffffff"], false);
    expect(luminance(light)).toBeLessThan(luminance("#c6f432"));
    const dark = readableOn("#1d4ed8", ["#14140f"], true);
    expect(luminance(dark)).toBeGreaterThan(luminance("#1d4ed8"));
  });
});

describe("style tokens in skins.css", () => {
  for (const skin of SKINS) {
    for (const mode of ["light", "dark"] as Mode[]) {
      const t = () => skinTokens(skin.id, mode);
      it(`${skin.id}/${mode}: the preview in skins.ts is the same as the CSS`, () => {
        const p = skin.preview[mode];
        expect(t().bg).toBe(p.bg);
        expect(t().surface).toBe(p.surface);
        expect(t().text).toBe(p.ink);
        expect(t().accent).toBe(p.accent);
      });
      it(`${skin.id}/${mode}: text contrast (AA 4.5)`, () => {
        const k = t();
        const pairs: [string, string, string][] = [
          ["text", "bg", k.text + "|" + k.bg],
          ["text", "surface", k.text + "|" + k.surface],
          ["text", "raised", k.text + "|" + k.raised],
          ["muted", "bg", k.muted + "|" + k.bg],
          ["muted", "surface", k.muted + "|" + k.surface],
          ["muted", "raised", k.muted + "|" + k.raised],
          ["primary", "bg", k.primary + "|" + k.bg],
          ["primary", "surface", k.primary + "|" + k.surface],
          ["primary", "tint", k.primary + "|" + k.tint],
          ["primary", "raised", k.primary + "|" + k.raised],
          ["on-tint", "tint", k["on-tint"] + "|" + k.tint],
          ["on-accent", "accent", k["on-accent"] + "|" + k.accent],
          ["on-hero", "hero", k["on-hero"] + "|" + k.hero],
          ["focus", "surface", k.focus + "|" + k.surface],
        ];
        const bad = pairs.filter(([, , v]) => contrast(...(v.split("|") as [string, string])) < 4.5).map(([a, b, v]) => `${a} di ${b} ${contrast(...(v.split("|") as [string, string])).toFixed(2)}`);
        expect(bad).toEqual([]);
      });
      it(`${skin.id}/${mode}: the shared status colors are readable on the backgrounds of the style`, () => {
        const k = t();
        const b = baseTokens(mode);
        const bad: string[] = [];
        for (const s of ["ok", "warn", "bad"]) {
          const c = k[s] ?? b[s]; // a style may override a status color when the default has too little contrast on its background
          for (const back of [k.bg, k.surface, k.raised, k.tint]) if (contrast(c, back) < 4.5) bad.push(`${s} di ${back}`);
          if (contrast(c, k[s + "-bg"] ?? b[s + "-bg"]) < 4.5) bad.push(`${s} di ${s}-bg`);
        }
        expect(bad).toEqual([]);
      });
    }
  }
});

describe("kelengkapan", () => {
  it("every style has a light and a dark block and structure rules", () => {
    for (const s of SKINS) {
      expect(skinsCss).toContain(`html[data-skin="${s.id}"][data-theme="light"]`);
      expect(skinsCss).toContain(`html[data-skin="${s.id}"][data-theme="dark"]`);
      expect(skinsCss).toContain(`html[data-skin="${s.id}"] .hero`);
    }
  });
  it("primary buttons use the accent tokens", () => {
    expect(baseCss).toMatch(/\.btn-primary \{[^}]*var\(--accent/);
    expect(baseCss).toMatch(/\.btn-primary \{[^}]*var\(--on-accent/);
  });
});

describe("table rules in the styles", () => {
  it("th selectors must be limited to thead: a th in tbody is the cell with the row name, not a column title (the black line defect)", () => {
    const bad = skinsCss.split("\n").filter((l) => /\.tbl\s+th\b/.test(l) && !/\.tbl\s+thead\s+th\b/.test(l));
    expect(bad).toEqual([]);
  });
  it("a style changes the row height through --cell-y, not through the padding of cells: on phones the rows become cards without padding (values used to sit 10px below their label)", () => {
    const bad = skinsCss.split("\n").filter((l) => /\.tbl\b/.test(l) && !/thead/.test(l) && /padding/.test(l));
    expect(bad).toEqual([]);
    expect(baseCss).toMatch(/\.tbl \{ --cell-y: \d+px;/);
  });
  it("the cards of the Apps page share fixed column widths (Version and Port used to start somewhere else in every card)", () => {
    const apps = read("./pages/Apps.tsx");
    expect(baseCss).toMatch(/\.svc-cols \{ table-layout: fixed; \}/);
    expect(apps).toMatch(/<table className="[^"]*\bsvc-cols\b[^"]*">\s*<colgroup><col \/>(<col style=\{\{ width: "\d+px" \}\} \/>){4}<\/colgroup>/);
  });
});

describe("Studio is the default style", () => {
  const themeJs = read("../public/theme.js");
  const html = read("../index.html");

  it("default, first in the order, and set in index.html", () => {
    expect(DEFAULT_SKIN).toBe("studio");
    expect(SKINS[0].id).toBe(DEFAULT_SKIN);
    expect(html).toMatch(/<html[^>]*data-skin="studio"/);
    expect(html).toContain(`<meta name="theme-color" content="${SKINS[0].preview.light.bg}"`);
    expect(html.indexOf("theme-color")).toBeLessThan(html.indexOf("/theme.js")); // the script fills in the meta that is already there
  });

  /** Runs theme.js the way a browser does before CSS and React are loaded. */
  const firstPaint = (store: Record<string, string>, systemDark = false) => {
    const attrs: Record<string, string> = {};
    const doc = { documentElement: { setAttribute: (k: string, v: string) => void (attrs[k] = v) }, querySelector: () => ({ setAttribute: (_: string, v: string) => void (attrs.color = v) }) };
    new Function("localStorage", "window", "document", themeJs)({ getItem: (k: string) => store[k] ?? null }, { matchMedia: () => ({ matches: systemDark }) }, doc);
    return attrs;
  };
  it("theme.js sets the same style and browser bar color as skins.ts before the first paint (no flash)", () => {
    for (const s of SKINS)
      for (const mode of ["light", "dark"] as Mode[])
        expect(firstPaint({ "panel-skin": s.id, "panel-theme": mode })).toMatchObject({ "data-skin": s.id, "data-theme": mode, color: s.preview[mode].bg });
  });
  it("theme.js: nothing chosen or a broken value = Studio, the mode follows the system", () => {
    for (const v of [undefined, "", "<script>", "constructor", "kertas", "bengkel", "mesin", "kaca"]) expect(firstPaint(v === undefined ? {} : { "panel-skin": v })["data-skin"]).toBe(DEFAULT_SKIN);
    expect(firstPaint({}, true)).toMatchObject({ "data-theme": "dark", color: SKINS[0].preview.dark.bg });
  });
  it("the Studio fonts are in the main CSS (main.tsx), they do not arrive later through a dynamic import", () => {
    for (const w of ["400", "600"]) expect(read("./main.tsx")).toContain(`import "@fontsource/archivo/latin-${w}.css"`);
  });
});

describe("defects that used to recur in many styles", () => {
  it("every var(--x) in the CSS is defined, and scale tokens get no fallback (before: --r2, --s6, --r never existed; a 12px fallback for --s3, which is 16px)", () => {
    const all = (baseCss + skinsCss).replace(/\/\*[\s\S]*?\*\//g, "");
    const defined = new Set([...all.matchAll(/(--[a-z0-9-]+)\s*:/g)].map((m) => m[1]));
    const inline = new Set(["--c"]); // set by components through style
    expect([...new Set([...all.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1]))].filter((v) => !defined.has(v) && !inline.has(v))).toEqual([]);
    expect(all.match(/var\(--(s\d|t-\w+|r-\w+|ctl|tap|line|line-soft|mono|warn),/g) ?? []).toEqual([]);
  });
  const root = tokens(baseCss, ":root");
  const all = (id: string, mode: Mode): Record<string, string> => ({ ...root, ...baseTokens(mode), ...skinTokens(id, mode) });
  /** Turns a value `color-mix(in srgb, var(--a) N%, var(--b))` into hex. */
  const mixed = (v: string, k: Record<string, string>) => {
    const m = /color-mix\(in srgb, var\(--([\w-]+)\) (\d+)%, var\(--([\w-]+)\)\)/.exec(v);
    if (!m) throw new Error("bukan color-mix: " + v);
    return mix(k[m[3]], k[m[1]], Number(m[2]) / 100);
  };
  const each = (f: (id: string, mode: Mode, k: Record<string, string>) => string[]) => SKINS.flatMap((s) => (["light", "dark"] as Mode[]).flatMap((m) => f(s.id, m, all(s.id, m)).map((x) => `${s.id}/${m}: ${x}`)));

  it("the border of fields and of switches that are off is >= 3:1 on cards and on the background", () => {
    expect(each((_, __, k) => [k.surface, k.bg].filter((b) => contrast(mixed(k["field-line"], k), b) < 3))).toEqual([]);
    expect(baseCss).toMatch(/\ninput, select, textarea \{[^}]*border: 1px solid var\(--field-line\)/);
    expect(baseCss).toMatch(/\.switch \{[^}]*background: var\(--field-line\)/);
  });
  it("data series are readable (3:1) and can be told apart", () => {
    // OKLab distance: the green --ok and --series2 of Studio used to be only 0.05 apart
    const lab = (h: string) => {
      const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
      const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
      const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
      const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
      return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
    };
    const far = (a: string, b: string) => Math.hypot(...lab(a).map((v, i) => v - lab(b)[i]));
    const names = ["primary", "series2", "series3", "series4"];
    expect(
      each((_, __, k) => [
        ...names.filter((n) => contrast(k[n], k.surface) < 3),
        ...names.flatMap((a, i) => names.slice(i + 1).filter((b) => far(k[a], k[b]) < 0.1).map((b) => `${a} ~ ${b} ${far(k[a], k[b]).toFixed(3)}`)),
      ]),
    ).toEqual([]);
    expect(baseCss).not.toMatch(/\.s\d \.line \{ stroke: var\(--(ok|warn|bad)\)/); // status colors are not data colors
  });
  it("a hovered primary button stays >= 4.5:1", () => {
    const hover = (id: string, mode: Mode) => skinTokens(id, mode)["hover-mix"] ?? (mode === "dark" ? "#ffffff" : "#000000");
    expect(each((id, mode, k) => (contrast(mix(k.accent, hover(id, mode), 0.12), k["on-accent"]) < 4.5 ? ["on-accent saat disorot"] : []))).toEqual([]);
    expect(baseCss).toMatch(/\.btn-primary:hover[^}]*var\(--hover-mix\)/);
  });
  it("a sidebar with its own background sets the color of its focus ring and close button (the ring used to be 1.3-2.2:1, the close button 1.0:1)", () => {
    const bad: string[] = [];
    for (const [id, bg] of [["terakota", "side"], ["laut", "side"]] as const) {
      const rule = new RegExp(`html\\[data-skin="${id}"\\] \\.side \\{([^}]*)\\}`).exec(skinsCss)?.[1] ?? "";
      const focus = /--focus: var\(--([\w-]+)\)/.exec(rule)?.[1];
      for (const mode of ["light", "dark"] as Mode[]) {
        const k = all(id, mode);
        if (!focus || contrast(k[focus], k[bg]) < 3) bad.push(`${id}/${mode} fokus`);
      }
      if (!new RegExp(`html\\[data-skin="${id}"\\] \\.side :is\\(\\.brand, \\.btn-ghost\\)`).test(skinsCss)) bad.push(`${id} tombol tutup`);
    }
    // .brand is also used by the sign-in page, on a normal card: its color may only be changed inside .side
    for (const l of skinsCss.split("\n")) if (/(^|, )html\[data-skin="\w+"\] \.brand[ ,]/.test(l)) bad.push(l.slice(0, 80));
    expect(bad).toEqual([]);
  });
  it("disabled items and captions are muted through color, not through opacity on text", () => {
    const dim = [...(baseCss + skinsCss).replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
      .filter(([, sel, body]) => /(:disabled|\.off|-sub|-hint)\b/.test(sel) && !/\.switch|\.hero/.test(sel) && /(^|[\s;])opacity:\s*0?\.\d/.test(body))
      .map(([, sel]) => sel.trim());
    expect(dim).toEqual([]);
    expect(baseCss).toMatch(/\.btn:disabled:not\(\.refresh-btn\) \{[^}]*color: var\(--muted\)/);
  });
  it("the line of the chosen tab stays inside its row (the row scrolls and cuts off what sticks out: at 125% zoom the line was gone)", () => {
    const rules = [...(baseCss + skinsCss).replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => [sel.trim(), body]);
    const of = (name: RegExp) => rules.filter(([sel]) => name.test(sel));
    expect(of(/\.f?tab(?![\w-])/).filter(([, body]) => /margin[\w-]*:[^;]*-\d/.test(body)).map(([sel]) => sel)).toEqual([]);
    expect(of(/\.f?tabs(?![\w-])/).filter(([, body]) => /border-bottom:\s*[1-9]/.test(body)).map(([sel]) => sel)).toEqual([]);
    for (const row of [".tabs", ".ftabs"]) expect(rules.find(([sel]) => sel === row)?.[1]).toContain("box-shadow: inset 0 -1px 0 var(--line)");
  });
  it("a time that was not recorded is a column like the others, also in the legend, where a lone low line looked like a broken character", () => {
    const rules = [...(baseCss + skinsCss).replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => [sel.trim(), body]);
    const none = rules.filter(([sel]) => sel.includes(".up-none"));
    expect(none.length).toBeGreaterThan(1);
    expect(none.filter(([, body]) => /(?:^|[\s;])(?:height|top:\s*auto|display|inset)/.test(body))).toEqual([]);
    expect(rules.filter(([sel, body]) => sel.startsWith(".up-legend") && body.includes("align-items"))).toEqual([]); // centered, as every .legend
  });
  it("no style gives fields a border of their own (it would double the border of a field inside a bordered box)", () => {
    const rules = skinsCss.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g);
    expect([...rules].filter(([, sel, body]) => /\b(input|select|textarea)\b/.test(sel) && /border/.test(body)).map(([, sel]) => sel.trim())).toEqual([]);
  });
});
