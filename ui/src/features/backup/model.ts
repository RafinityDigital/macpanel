/** The single backup location: types from `macpanel backup loc list` and the rules for choosing/moving. The disks come from the system, no name is hard-coded. */

export const INTERNAL = "internal";

export interface BackupLoc {
  id: string;
  /** Name of the disk (from /Volumes); empty for the internal disk. */
  name: string;
  kind: "internal" | "external";
  mounted: boolean;
  active: boolean;
  /** Number of backups recorded in the catalog for this location. */
  count: number;
  fs: string;
  total: number;
  free: number;
  writable: boolean;
  /** A format without file permissions (exFAT/FAT/NTFS): anyone who plugs in the disk can read the contents of the backups. */
  weak_perms: boolean;
  /** Backups found directly on this disk (e.g. from earlier use). */
  found: number;
  /** false: the disk name has characters outside the safe pattern (e.g. parentheses), the server refuses it. */
  supported?: boolean;
  /** Folder where backups are stored at this location (~/... or /Volumes/<disk>/...). */
  path?: string;
}

export interface LocsResponse {
  active: string;
  locations: BackupLoc[];
}

/** A complete backup always has SHA256SUMS (written last). Without it: a copy that was cut off because the disk was unplugged or the Mac died while copying.
 *  Mirrors `incomplete()` in backuploc.py. */
export const isWhole = (r: { files: string[] }): boolean => r.files.includes("SHA256SUMS");

/** Backups made for an update that are kept next to the ordinary ones. Same number as KEEP_UPDATES in backuploc.py. */
export const KEEP_UPDATES = 2;
/** Made by an update, not by the schedule or by hand: it does not take the turn of the schedule and has a retention of its own. */
export const isForUpdate = (r: { purpose?: string }): boolean => r.purpose === "update";

/** Archive of .env files and passwords, encrypted. Exists only when the age public key is set. */
export const SECRETS = "secrets.tar.gz.age";
/** The Secrets in backups card on the Backups page, and its address. */
export const SECRETS_ID = "bk-rahasia";
export const SECRETS_URL = "#/backup/rahasia";

/** GET /api/backups/secrets. `key` is shortened; empty = not set. `ok`: the stored key is intact. `installed`: the age program is on this Mac. */
export interface SecretsState { key: string; ok: boolean; installed: boolean }
export type SecretsMode = "off" | "broken" | "noage" | "on";
/** Only "on" means the next backup includes the secrets. */
export const secretsMode = (s: SecretsState): SecretsMode => (!s.key ? "off" : !s.ok ? "broken" : !s.installed ? "noage" : "on");
/** File written by cli/backup.sh -> its contents in words the user knows. Starts with "ops." = an i18n key, anything else is a product name. */
const MAIN: Record<string, string> = {
  "postgres-all.sql.gz": "PostgreSQL",
  "mysql-all.sql.gz": "MySQL",
  "mariadb-all.sql.gz": "MariaDB",
  "developer.tar.gz": "ops.bk.part.sites",
  "folders.tar.gz": "ops.bk.part.folders",
  [SECRETS]: "ops.bk.part.secrets",
};
const MORE: Record<string, string> = {
  "config.tar.gz": "ops.bk.part.config",
  "panel.db": "ops.bk.part.panel",
  "dotfiles.tar.gz": "ops.bk.part.dot",
  "ssh-public-keys.tar.gz": "ops.bk.part.ssh",
};
/** Check file and list of contents: not something a user restores. */
const META = new Set(["SHA256SUMS", "manifest.json"]);
const DOCKER_DUMP = /^docker-.+\.sql\.gz$/;
type Tr = (k: string, v?: Record<string, string | number>) => string;

/** What is in a backup, for people: `main` is what you look for when you need a backup, `more` is the rest. Unknown files go to `main` by name, not hidden. */
export function backupParts(files: readonly string[], t: Tr): { main: string[]; more: string[] } {
  const pick = (m: Record<string, string>) => Object.entries(m).filter(([f]) => files.includes(f)).map(([, v]) => (v.startsWith("ops.") ? t(v) : v));
  const docker = files.filter((f) => DOCKER_DUMP.test(f)).length;
  const rest = files.filter((f) => !(f in MAIN) && !(f in MORE) && !META.has(f) && !DOCKER_DUMP.test(f));
  return { main: [...pick(MAIN), ...(docker ? [t("ops.bk.part.docker", { n: docker })] : []), ...rest], more: pick(MORE) };
}

/** One sentence for the Contents column; `full` for the tooltip and the search. */
export function partsText(files: readonly string[], t: Tr): { short: string; full: string } {
  const { main, more } = backupParts(files, t);
  const full = [...main, ...more].join(", ");
  return { short: main.length && more.length > 1 ? [...main, t("ops.bk.part.more", { n: more.length })].join(", ") : full, full };
}

/**
 * The row that stays: the newest complete backup that can be read now, or simply the newest one when none is complete. Names are timestamps, so they sort by age.
 * With a copy on two disks the one in the active location stays, and the other one may go.
 */
export function keptRow<R extends { name: string; loc: string; available: boolean; files: string[] }>(rows: readonly R[], activeId: string): R | undefined {
  const here = rows.filter((r) => r.available);
  const whole = here.filter(isWhole);
  const pool = whole.length ? whole : here;
  const newest = pool.reduce((a, r) => (r.name > a ? r.name : a), "");
  const same = pool.filter((r) => r.name === newest);
  return same.find((r) => r.loc === activeId) ?? same[0];
}

/** Another copy of the same backup that can be read now. */
export const copyOf = <R extends { name: string; loc: string; available: boolean }>(rows: readonly R[], r: R): R | undefined =>
  rows.find((x) => x.available && x.name === r.name && x.loc !== r.loc);

export interface HealthRow {
  name: string;
  at: number;
  loc: string;
  files: string[];
  available: boolean;
  /** Database engines that were left out (pgsql, mysql, mariadb); empty or missing = complete. */
  skipped?: string[];
  /** "update" = made for an update; missing = an ordinary one. */
  purpose?: string;
}

/**
 * When was the last backup? Only complete ones count. `last` may be on a disk that is unplugged; `readable` is one that can be read now.
 * `late`: more than a day past its schedule. One day of grace, because a sleeping Mac delays the backup until it wakes up. The schedule goes by the last ordinary
 * backup; one that was made for an update only counts while there is no other (the same as TurnAt on the server).
 */
export function backupHealth<R extends HealthRow>(rows: readonly R[], cfg: { enabled: boolean; every_days: number } | null, now = Date.now() / 1000): { last: R | null; readable: R | null; late: boolean } {
  const whole = rows.filter(isWhole).sort((a, b) => b.at - a.at);
  const last = whole[0] ?? null;
  const turn = whole.find((r) => !isForUpdate(r)) ?? last;
  return { last, readable: whole.find((r) => r.available) ?? null, late: !!cfg?.enabled && !!turn && now - turn.at > (cfg.every_days + 1) * 86400 };
}

/** Why a backup is on the delete list (text from `macpanel backup prune --dry-run`) -> i18n key; null = unknown text, shown as it is. */
export function pruneReason(raw: string): { key: "ops.bc.r.keep" | "ops.bc.r.update" | "ops.bc.r.days" | "ops.bc.r.partial"; n: number } | null {
  if (raw === "salinan yang terputus") return { key: "ops.bc.r.partial", n: 0 };
  const keep = /^melebihi (\d+) backup terakhir$/.exec(raw);
  if (keep) return { key: "ops.bc.r.keep", n: Number(keep[1]) };
  const update = /^melebihi (\d+) backup sebelum pembaruan$/.exec(raw);
  if (update) return { key: "ops.bc.r.update", n: Number(update[1]) };
  const days = /^lebih tua dari (\d+) hari$/.exec(raw);
  return days ? { key: "ops.bc.r.days", n: Number(days[1]) } : null;
}

export type Pick = "ok" | "unmounted" | "readonly" | "unsupported";

/** Can it be chosen? A disk that is unplugged or cannot be written to stays visible (so that the list does not vanish) but cannot be chosen. */
export function pickable(l: BackupLoc): Pick {
  if (!l.mounted) return "unmounted";
  if (!l.writable) return "readonly";
  if (l.supported === false) return "unsupported";
  return "ok";
}

const FS: Record<string, string> = { exfat: "exFAT", apfs: "APFS", msdos: "FAT", ntfs: "NTFS", hfs: "HFS+" };
export const fsLabel = (fs: string): string => FS[fs] ?? (fs ? fs.toUpperCase() : "");

/** Display name of a location id: internal is translated, a disk uses its name (without the prefix /Volumes/). */
export function locLabel(id: string, internalLabel: string): string {
  return id === INTERNAL ? internalLabel : id.replace(/^\/Volumes\//, "");
}

export interface RowLoc {
  loc: string;
  available: boolean;
}

/** A backup that can be moved to the active location: readable now, and no copy of it there yet. */
export const canMove = <R extends RowLoc & { name: string }>(r: R, active: string, rows: readonly R[]): boolean =>
  r.available && r.loc !== active && !rows.some((x) => x.name === r.name && x.loc === active);

/** The active location from the list; null until it is loaded. */
export const activeOf = (d: LocsResponse | null | undefined): BackupLoc | null => d?.locations.find((l) => l.active) ?? null;

// ---------------------------------------------------------------- archive browser

export interface LsEntry {
  name: string;
  dir: boolean;
  /** File: its size; folder: the total size of everything in it. */
  size: number;
  mtime: number;
  /** false: the name has characters that cannot be opened/extracted. */
  ok: boolean;
}

export interface LsArchive {
  name: string;
  part: string;
  file: string;
  /** Full path of the archive (~/... or /Volumes/<disk>/...). */
  path: string;
  loc: string;
  disk: string;
  size: number;
  at: number;
  files: number;
  bytes: number;
}

export interface LsResponse {
  prefix: string;
  entries: LsEntry[];
  truncated: boolean;
  missing: boolean;
  archive: LsArchive;
}

export const joinPath = (prefix: string, name: string): string => (prefix ? `${prefix}/${name}` : name);

/** Breadcrumbs: [{label, path}] from the root; the root itself is not included. */
export function crumbsOf(prefix: string): { label: string; path: string }[] {
  const parts = prefix ? prefix.split("/") : [];
  return parts.map((label, i) => ({ label, path: parts.slice(0, i + 1).join("/") }));
}

/** Target folder and number of entries from the output of `macpanel backup extract` ("OK: 12 entri diekstrak ke /jalur (berkas asli ...)"). */
export function parseExtract(out: string): { n: number; path: string } | null {
  const m = /OK:\s+(\d+)\s+entri diekstrak ke\s+(.+?)\s+\(berkas asli/.exec(out);
  return m ? { n: Number(m[1]), path: m[2] } : null;
}

/** A path with the home prefix shortened to ~ for display. */
export const tildePath = (p: string): string => p.replace(/^\/Users\/[^/]+(?=\/|$)/, "~");
