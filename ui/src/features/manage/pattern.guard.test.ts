import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// Isian ber-pattern tanpa title hanya memunculkan "cocokkan dengan format yang diminta" dari browser, tanpa menyebut formatnya.
const files = [
  ...["Databases", "DbUsers", "DbAccess", "DbConfig", "RedisBrowser", "Installer", "Deploy", "Webhook", "Apps"].map((f) => `src/pages/${f}.tsx`),
  ...["sites", "db"].flatMap((d) => readdirSync(`src/features/${d}`).filter((f) => f.endsWith(".tsx") && !f.includes(".test.")).map((f) => join("src/features", d, f))),
];

it("isian ber-pattern di Website, Aplikasi, dan Database menjelaskan formatnya lewat title", () => {
  const inputs = files.flatMap((f) => [...readFileSync(f, "utf8").matchAll(/<input\b[^\n]*?\bpattern=[^\n]*?\/>/g)].map((m) => ({ f, tag: m[0] })));
  expect(inputs.length).toBeGreaterThan(5);
  expect(inputs.filter((i) => !/\btitle=/.test(i.tag)).map((i) => i.f)).toEqual([]);
});
