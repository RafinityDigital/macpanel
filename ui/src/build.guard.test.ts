import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import config from "../vite.config";

describe("build", () => {
  // The running panel serves ui/dist from disk. A build that empties the folder first and then fails leaves that panel without its interface.
  it("does not touch the served folder before the new interface is ready", () => {
    const { scripts } = JSON.parse(readFileSync("package.json", "utf8")) as { scripts: Record<string, string> };
    expect(scripts.build).not.toMatch(/\brm\b|rimraf|\bdel\b/);
    expect(scripts.build).toMatch(/&& vite build$/);
    expect(scripts.build).toMatch(/^tsc --noEmit /);
    expect(config).toMatchObject({ build: { outDir: "dist", emptyOutDir: true } }); // Vite itself removes the old files, just before it writes
  });
});
