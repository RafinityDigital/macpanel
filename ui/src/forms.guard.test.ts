// Form guard: every text field must have a placeholder (a real example) unless it really does not need one. Scans the source, not the DOM, so that a new field
// without an example fails right away in make check.
import { describe, expect, it } from "vitest";

const sources = import.meta.glob("./**/*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

const SKIP_TYPES = /type="(checkbox|radio|hidden|file|time|date|search|color)"/; // date and time use the browser's own picker, a placeholder is not shown
const ALLOW = new Set(["./features/sites/ConfigEditor.tsx"]); // full config editor: it holds a file, not an example

describe("form guard", () => {
  it("every input and textarea has a placeholder", () => {
    const bad: string[] = [];
    for (const [rel, src] of Object.entries(sources)) {
      if (ALLOW.has(rel)) continue;
      const lines = src.split("\n");
      lines.forEach((ln: string, i: number) => {
        if (!/<(input|textarea)\b/.test(ln)) return;
        let chunk = ln;
        for (let k = i + 1; k < lines.length && !/\/>|<\/textarea>/.test(chunk); k++) chunk += " " + lines[k];
        if (SKIP_TYPES.test(chunk) || chunk.includes("placeholder=")) return;
        bad.push(`${rel}:${i + 1}`);
      });
    }
    expect(bad).toEqual([]);
  });

  it("dialogs use data-autofocus, not autoFocus (autoFocus steals the focus before the dialog has saved its trigger, so the focus does not return)", () => {
    const bad = Object.entries(sources)
      .filter(([rel]) => rel !== "./App.tsx" && !rel.endsWith(".test.tsx"))
      .filter(([, src]) => /\sautoFocus[\s/>=]/.test(src))
      .map(([rel]) => rel);
    expect(bad).toEqual([]);
  });
});
