import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { fromPaste, hasPrivateKey, keyProblem, type KeyProblem } from "./ageKey";

const rows: { what: string; key: string; problem: KeyProblem }[] = JSON.parse(readFileSync(join(__dirname, "../../../../internal/backup/testdata/recipients.json"), "utf8"));
const good = rows.filter((r) => !r.problem).map((r) => r.key);

describe("age public key", () => {
  it.each(rows.map((r) => [r.what, r] as const))("%s", (_, r) => {
    expect(keyProblem(r.key)).toBe(r.problem);
  });

  it("the examples cover both kinds of key and all three reasons", () => {
    expect(good.map((k) => k.length)).toEqual([62, 1959]);
    expect(new Set(rows.map((r) => r.problem))).toEqual(new Set(["", "private", "shape", "broken"]));
  });

  it("a Public key line from age-keygen and a key broken across lines are accepted as they are", () => {
    for (const k of good) {
      for (const text of [`Public key: ${k}\n`, `# public key: ${k}`, `  ${k} `, k.replace(/(.{40})/g, "$1\n")]) expect(keyProblem(fromPaste(text))).toBe("");
    }
    // Two keys at once do not turn into one "valid" key.
    expect(keyProblem(fromPaste(good.join("\n")))).not.toBe("");
  });

  it("a private key is recognized even when broken across lines or in the middle of other text", () => {
    for (const r of rows) expect(hasPrivateKey(r.key), r.what).toBe(r.problem === "private");
    expect(hasPrivateKey(`# public key: ${good[0]}\nAGE-SECRET-\nKEY-1XYZ`)).toBe(true);
  });
});
