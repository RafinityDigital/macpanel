import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

/** A table is wider than its frame by --tbl-out on both sides, so that the row highlight does not touch the text. The padding of .tbl-wrap has to be at least
 *  that wide, or the frame cuts the table off on the left and scrolls sideways. */
const css = readFileSync(join(__dirname, "styles.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const SPACE: Record<string, number> = { "0": 0, "0px": 0, "var(--s1)": 4, "var(--s2)": 8, "var(--s3)": 16, "var(--s4)": 24 };

type Frame = { sel: string; pad: string; out: string | undefined };

function frames(text: string): Frame[] {
  const found: Frame[] = [];
  for (const [, sel, body] of text.matchAll(/([^{}]*\.tbl-wrap[^{}]*)\{([^{}]*)\}/g)) {
    const inline = /(?:^|;)\s*padding-inline:\s*([^;]+)/.exec(body)?.[1].trim();
    const all = /(?:^|;)\s*padding:\s*([^;]+)/.exec(body)?.[1].trim().split(/\s+(?![^(]*\))/);
    const pad = inline ?? all?.[1] ?? all?.[0];
    if (pad !== undefined) found.push({ sel: sel.trim(), pad, out: /--tbl-out:\s*([^;]+)/.exec(body)?.[1].trim() });
  }
  return found;
}

const cutOff = (text: string) => frames(text).filter((f) => !(SPACE[f.pad] >= SPACE[f.out ?? "var(--s3)"])).map((f) => f.sel);

describe("tables and their frames", () => {
  it("sees the frame that cut the tables of the Documentation off", () => {
    expect(cutOff(".docs-body .tbl-wrap { margin: 0; padding: 0; }")).toEqual([".docs-body .tbl-wrap"]);
    expect(cutOff(".x .tbl-wrap { --tbl-out: 0px; margin: 0; padding: 0; } .y .tbl-wrap { padding-inline: var(--s3); } .tbl-wrap { padding: 4px var(--s4); }")).toEqual([]);
  });

  it("no frame is narrower than what the table sticks out", () => {
    expect(frames(css).length).toBeGreaterThanOrEqual(4);
    expect(cutOff(css)).toEqual([]);
  });

  it("the table takes its extra width from the frame", () => {
    expect(css).toMatch(/\.tbl \{ margin-inline: calc\(var\(--tbl-out\) \* -1\); width: calc\(100% \+ var\(--tbl-out\) \* 2\); \}/);
  });

  it("a table in the Documentation keeps its distance from the heading above it", () => {
    expect(css).toMatch(/\.docs-body > \* \+ \.tbl-wrap \{ margin-top: var\(--s3\); \}/);
  });
});
