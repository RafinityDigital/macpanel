// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QrCode } from "./QrCode";

// Matrices that the scanner of macOS has read back correctly; internal/qr/qr_test.go guards them.
const proven = JSON.parse(readFileSync("../internal/qr/testdata/proven.json", "utf8")) as { uris: { text: string; rows: string[] }[] };

/** Reads the drawing back: which modules the black path covers. */
function read(svg: Element) {
  const n = Number(svg.getAttribute("viewBox")!.split(" ")[2]);
  const at = Array.from({ length: n }, () => Array<string>(n).fill("0"));
  for (const [, x, y, w] of svg.querySelector("path")!.getAttribute("d")!.matchAll(/M(\d+) (\d+)h(\d+)v1h-\3z/g)) for (let i = 0; i < Number(w); i++) at[Number(y)][Number(x) + i] = "1";
  return at.map((r) => r.join(""));
}

afterEach(cleanup);

describe("QR code", () => {
  it("draws the matrix from the server as it is, with a white margin of 4 modules and at least 200 px wide", () => {
    expect(proven.uris.length).toBeGreaterThan(4);
    for (const { rows } of proven.uris) {
      render(<QrCode rows={rows} label="Code" />);
      const svg = screen.getByRole("img", { name: "Code" });
      const n = rows.length + 8;
      const got = read(svg);
      expect(got.slice(4, -4).map((r) => r.slice(4, -4))).toEqual(rows);
      const edge = [...got.slice(0, 4), ...got.slice(-4), ...got.map((r) => r.slice(0, 4) + r.slice(-4))].join("");
      expect(edge).not.toContain("1");
      const size = Number(svg.getAttribute("width"));
      expect(size).toBeGreaterThanOrEqual(200);
      expect(size % n, "one module must be a whole number of pixels").toBe(0);
      cleanup();
    }
  });

  it("is always black on white: the colours do not follow the theme", () => {
    render(<QrCode rows={proven.uris[0].rows} label="Code" />);
    const svg = screen.getByRole("img");
    const n = proven.uris[0].rows.length + 8;
    const bg = svg.querySelector("rect")!;
    expect([bg.getAttribute("fill"), bg.getAttribute("width"), bg.getAttribute("height")]).toEqual(["#fff", `${n}`, `${n}`]);
    expect(svg.querySelector("path")!.getAttribute("fill")).toBe("#000");
    const css = readFileSync("src/styles.css", "utf8") + readFileSync("src/skins.css", "utf8");
    for (const rule of css.match(/[^{}]*\.qr\b[^{}]*\{[^}]*\}/g) ?? []) expect(rule).not.toMatch(/fill|filter|invert|opacity|mix-blend/);
  });
});
