import { useEffect, useState } from "react";
import { get } from "../../api";
import { isOperator } from "../../role";

/** There is no hardcoded list of versions: the real list comes from the server, so 8.6, 8.7 etc. appear by themselves. */

export const sortVersions = (vs: readonly string[]): string[] => [...new Set(vs)].sort((a, b) => a.split(".").map(Number).reduce((d, x, i) => d || x - Number(b.split(".")[i]), 0));

/** List of PHP versions for the form options: those installed on the server (sorted by number); empty until it is loaded. */
export function usePhpVersions(): string[] {
  const [vs, setVs] = useState<string[]>([]);
  useEffect(() => {
    let off = false;
    get<{ php: { version: string; installed: boolean }[] }>("/api/php")
      .then((r) => {
        const got = r.php.filter((p) => p.installed).map((p) => p.version);
        if (!off && got.length > 0) setVs(sortVersions(got));
      })
      .catch(() => {});
    return () => {
      off = true;
    };
  }, []);
  return vs;
}

/** a >= b for "major.minor" versions (as numbers, not as text: 8.10 is newer than 8.5). */
export const phpAtLeast = (a: string, b: string): boolean => {
  const [a1 = 0, a2 = 0] = a.split(".").map(Number);
  const [b1 = 0, b2 = 0] = b.split(".").map(Number);
  return a1 > b1 || (a1 === b1 && a2 >= b2);
};

/** Default version in forms: the server's default PHP CLI when it is installed, otherwise the newest installed one; empty until the data is loaded. */
export const pickPreferred = (def: string, installed: readonly string[]): string => {
  const vs = sortVersions(installed);
  return def && vs.includes(def) ? def : (vs[vs.length - 1] ?? "");
};

export function usePhpPreferred(): string {
  const [v, setV] = useState("");
  useEffect(() => {
    if (isOperator()) return; // only for making a site or changing its kind, which an operator does not do
    let off = false;
    get<{ default: string; installed: string[] }>("/api/php/default")
      .then((r) => {
        if (!off) setV(pickPreferred(r.default, r.installed));
      })
      .catch(() => {});
    return () => {
      off = true;
    };
  }, []);
  return v;
}

/** true only when the server has answered and no PHP is installed yet (not while still loading or after a failure). */
export function useNoPhp(): boolean {
  const [none, setNone] = useState(false);
  useEffect(() => {
    let off = false;
    get<{ php: { installed: boolean }[] }>("/api/php")
      .then((r) => {
        if (!off) setNone(!r.php.some((p) => p.installed));
      })
      .catch(() => {});
    return () => {
      off = true;
    };
  }, []);
  return none;
}
