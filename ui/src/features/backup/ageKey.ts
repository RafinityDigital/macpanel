/** Why a text is not an intact age public key; "" when it is. */
export type KeyProblem = "" | "private" | "shape" | "broken";

const LETTERS = "qpzry9x8gf2tvdw0s3jn54khce6mua7l";
const GEN = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3];
const PRIVATE = /age-secret-key-|private key/i;

/**
 * Shape and checksum (bech32) of an age public key: X25519, or the post-quantum hybrid that age-keygen creates since 1.4.
 * The same rule lives in internal/backup/secrets.go and cli/labcli/backupdest.py; all three share internal/backup/testdata/recipients.json.
 */
export function keyProblem(key: string): KeyProblem {
  if (PRIVATE.test(key)) return "private";
  if (!/^age1[0-9a-z]+$/.test(key)) return "shape";
  const [hrp, letters] = key.startsWith("age1pq1") ? ["age1pq", 1952] : ["age", 58];
  const data = [...key.slice(hrp.length + 1)].map((c) => LETTERS.indexOf(c));
  if (data.length !== letters || data.includes(-1)) return "broken";
  const head = [...hrp].map((c) => c.charCodeAt(0));
  let chk = 1;
  for (const v of [...head.map((c) => c >> 5), 0, ...head.map((c) => c & 31), ...data]) {
    const top = chk >>> 25;
    chk = ((chk & 0x1ffffff) << 5) ^ v;
    GEN.forEach((g, i) => { if ((top >> i) & 1) chk ^= g; });
  }
  return chk === 1 ? "" : "broken";
}

/** Pasted text that holds a private key, also when broken across lines. Checked before the text is kept anywhere. */
export const hasPrivateKey = (text: string): boolean => PRIVATE.test(text) || PRIVATE.test(text.replace(/\s+/g, ""));

/** The key from pasted text. age-keygen prints "Public key: age1...", and a key of 1,959 letters is often copied with line breaks; the checksum still guards the result. */
export const fromPaste = (text: string): string => text.trim().replace(/^#?\s*public key:/i, "").replace(/\s+/g, "");
