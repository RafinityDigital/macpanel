import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// A field with a pattern but without a title only brings up the browser's "match the requested format", without naming the format.
const files = [
  ...["Databases", "DbUsers", "DbAccess", "DbConfig", "RedisBrowser", "Installer", "Deploy", "Webhook", "Apps"].map((f) => `src/pages/${f}.tsx`),
  ...["sites", "db"].flatMap((d) => readdirSync(`src/features/${d}`).filter((f) => f.endsWith(".tsx") && !f.includes(".test.")).map((f) => join("src/features", d, f))),
];

it("fields with a pattern in Websites, Apps and Databases explain the format through title", () => {
  const inputs = files.flatMap((f) => [...readFileSync(f, "utf8").matchAll(/<input\b[^\n]*?\bpattern=[^\n]*?\/>/g)].map((m) => ({ f, tag: m[0] })));
  expect(inputs.length).toBeGreaterThan(5);
  expect(inputs.filter((i) => !/\btitle=/.test(i.tag)).map((i) => i.f)).toEqual([]);
});
