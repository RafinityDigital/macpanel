import type { Volume } from "./model";

/** Disk choice in the Disk space tab: all, the internal disk, or one external disk (its mount point). */
export type DiskSel = "all" | "internal" | string;

export interface VolDir {
  name: string;
  bytes: number;
}
export interface VolLarge {
  path: string;
  bytes: number;
  age_days: number;
}
export interface VolScan {
  at: number;
  mount: string;
  name: string;
  dirs: VolDir[];
  large: VolLarge[];
  large_total: number;
  complete: boolean;
  unreadable: string[];
  truncated: boolean;
}

/** Only the disks that can be chosen: mounted internal and external ones. Network disks and images are not scanned. */
export const pickable = (vols: Volume[]) =>
  vols.filter((v) => v.kind === "internal" || v.kind === "external");

/** A stored choice can be stale (disk disconnected): back to "all" when the disk is no longer there. */
export function validSel(sel: DiskSel, vols: Volume[]): DiskSel {
  if (sel === "all" || sel === "internal") return sel;
  return vols.some((v) => v.kind === "external" && v.mount === sel)
    ? sel
    : "all";
}

/** Which disks show for this choice. */
export function volsFor(sel: DiskSel, vols: Volume[]): Volume[] {
  const p = pickable(vols);
  if (sel === "all") return p;
  if (sel === "internal") return p.filter((v) => v.kind === "internal");
  return p.filter((v) => v.mount === sel);
}

/** Names of disks whose content was analyzed before but that are not mounted now: they are named, so that they do not vanish silently. */
export function missingScans(scans: Record<string, VolScan>, vols: readonly Volume[]): string[] {
  return Object.values(scans).filter((s) => !vols.some((v) => v.mount === s.mount)).map((s) => s.name);
}

/** The internal sections (usage of the home folder, cleanup, memory) show in "all" and "internal". */
export const showInternal = (sel: DiskSel) =>
  sel === "all" || sel === "internal";

/** Name of the row for files that are not in any folder (cli/labcli/volscan.py ROOT_FILES). */
export const ROOT_FILES = "(file di akar)";

/** Stored results from the server, validated: entries with the wrong shape are dropped, not guessed. */
export function parseScans(v: unknown): Record<string, VolScan> {
  const s = (v as { scans?: unknown } | null)?.scans;
  if (!s || typeof s !== "object") return {};
  const out: Record<string, VolScan> = {};
  for (const [k, d] of Object.entries(s as Record<string, VolScan>)) {
    const ok =
      d &&
      typeof d.mount === "string" &&
      d.mount === k &&
      Number.isFinite(d.at) &&
      Array.isArray(d.dirs) &&
      Array.isArray(d.large) &&
      d.dirs.every(
        (r) => r && typeof r.name === "string" && Number.isFinite(r.bytes),
      ) &&
      d.large.every(
        (r) =>
          r &&
          typeof r.path === "string" &&
          Number.isFinite(r.bytes) &&
          Number.isFinite(r.age_days),
      );
    if (ok)
      out[k] = {
        ...d,
        unreadable: Array.isArray(d.unreadable) ? d.unreadable : [],
        complete: d.complete === true,
        truncated: d.truncated === true,
      };
  }
  return out;
}

/** Full path for copying: mount point + relative path. */
export const fullPath = (mount: string, rel: string) =>
  `${mount.replace(/\/+$/, "")}/${rel.replace(/^\/+/, "")}`;
