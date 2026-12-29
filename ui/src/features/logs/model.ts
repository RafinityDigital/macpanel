/** Shared log viewer: data shape and rules, without React. */
import { tildePath } from "../backup/model";

export interface LogData {
  /** Oldest on top, newest at the bottom. */
  lines: string[];
  /** Source file, for display. */
  file?: string;
}

/** Line counts on offer; 500 is the server limit. */
export const SIZES = [100, 500];
export const FOLLOW_MS = 3000;

/** Output of `macpanel ... logs`: the first line "== <file>" names the file, also while it is still empty. */
export function splitLog(out: string): LogData {
  const m = /^== (.+)(?:\n|$)/.exec(out);
  const body = (m ? out.slice(m[0].length) : out).trimEnd();
  return { file: m ? tildePath(m[1]) : undefined, lines: body ? body.split("\n") : [] };
}

export function matching(lines: string[], q: string): string[] {
  const w = q.trim().toLowerCase();
  return w ? lines.filter((l) => l.toLowerCase().includes(w)) : lines;
}

/** Still at the bottom? With some slack, since scroll positions on high-density screens are not whole numbers. */
export const atEnd = (el: { scrollHeight: number; scrollTop: number; clientHeight: number }): boolean => el.scrollHeight - el.scrollTop - el.clientHeight < 24;

/** "toko-app-20261225-0733.log": name and local time, only letters that are safe in a file name. */
export function fileName(name: string, at = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${name.replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^[-.]+/, "") || "log"}-${at.getFullYear()}${p(at.getMonth() + 1)}${p(at.getDate())}-${p(at.getHours())}${p(at.getMinutes())}.log`;
}

/** Save text as a file on the device that has the panel open. */
export function saveText(name: string, lines: string[]) {
  const url = URL.createObjectURL(new Blob([`${lines.join("\n")}\n`], { type: "text/plain;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000); // Safari reads the blob after the click has returned
}
