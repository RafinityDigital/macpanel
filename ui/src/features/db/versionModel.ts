// Pure logic for the database "Change version" (tested in versionModel.test.ts).
export type DbEngine = "mariadb" | "mysql" | "pgsql";
export interface VerRow {
  version: string;
  installed: boolean;
  active: boolean;
  newer: boolean;
  formula: string;
}
export interface VersionsResp {
  engine: DbEngine;
  label: string;
  active: string;
  versions: VerRow[];
  note: string;
}
export type Mode = "rehearse" | "switch";

/** Status of one row. Order of priority: active, older (cannot be chosen), installed, available. */
export type RowState = "active" | "older" | "installed" | "available";
export const rowState = (r: VerRow): RowState => (r.active ? "active" : !r.newer ? "older" : r.installed ? "installed" : "available");

/** Only versions newer than the active one may be chosen (the server and the CLI refuse a downgrade). */
export const selectable = (r: VerRow): boolean => r.newer && !r.active;

/** The newest version that can be chosen, for the initial choice. null when there is none. */
export const defaultPick = (rows: VerRow[]): string | null => {
  const c = rows.filter(selectable);
  return c.length ? c[c.length - 1].version : null;
};

/** Installed choices first (no download): used as a hint, not as an automatic choice. */
export const hasInstalledNewer = (rows: VerRow[]): boolean => rows.some((r) => selectable(r) && r.installed);

/** The word that has to be retyped: the name of the target Homebrew formula (the same one the server works out). */
export const confirmWord = (rows: VerRow[], version: string): string => rows.find((r) => r.version === version)?.formula ?? "";

export const modeText = (m: Mode): "db.ver.modeRehearse" | "db.ver.modeSwitch" => (m === "rehearse" ? "db.ver.modeRehearse" : "db.ver.modeSwitch");
