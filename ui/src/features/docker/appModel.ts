import { decimalSep } from "../../i18n";
import { appDesc } from "../../serverText";
export type AppState = "not_installed" | "stopped" | "running" | "removed";

export type Category = "monitoring" | "database" | "developer" | "productivity" | "network" | "storage" | "media" | "other";

export const CATEGORIES: readonly Category[] = ["monitoring", "database", "developer", "productivity", "network", "storage", "media", "other"];

export interface AppInfo {
  id: string;
  name: string;
  desc: string;
  state: AppState;
  ref: string;
  site: string;
  containers: number;
  running: number;
  data_kept: boolean;
  kind: "git" | "image";
  category: Category;
  ram_mb: number;
  verified: boolean;
  source: string;
  notes: string;
  open_path?: string;
}

export interface AppRef {
  ref: string;
  kind: "tag" | "branch";
}

export interface AppVersions {
  refs: AppRef[];
  current: string;
}

export type Tone = "ok" | "warn" | "mute";

export const stateTone = (s: AppState): Tone => (s === "running" ? "ok" : s === "stopped" ? "warn" : "mute");

/** Default version: the newest release (tag); a branch only when there are no tags. null for an empty list. */
export function defaultRef(refs: AppRef[]): string | null {
  return refs.find((r) => r.kind === "tag")?.ref ?? refs[0]?.ref ?? null;
}

/** Installing needs a running Docker and an app that is not installed yet (or was removed with its data kept). */
export function installable(a: AppInfo, dockerRunning: boolean): boolean {
  return dockerRunning && (a.state === "not_installed" || a.state === "removed");
}

/** Removing always needs Docker: also for an app whose containers are already gone, because only Compose can remove its volumes and images. */
export function removable(a: AppInfo, dockerRunning: boolean): boolean {
  return dockerRunning && a.state !== "not_installed";
}

/** Deleting data cannot be undone: the app id has to be retyped. Without the data no typing is needed. */
export function removeReady(deleteData: boolean, typed: string, id: string): boolean {
  return !deleteData || typed === id;
}

export const siteUrl = (site: string): string | null => (/^[a-z0-9][a-z0-9.-]{0,60}$/.test(site) ? `https://${site}` : null);

/** Address of the Open button: site + entry path from the manifest (e.g. a console that is not at the root). An invalid path is ignored, never used raw. */
export function openUrl(a: Pick<AppInfo, "site" | "open_path">): string | null {
  const base = siteUrl(a.site);
  if (!base) return null;
  const p = a.open_path ?? "";
  return /^(\/[A-Za-z0-9._~/-]{0,100})?$/.test(p) && !p.includes("..") && !p.includes("//") ? base + p : base;
}

export const isInstalled = (a: AppInfo): boolean => a.state === "running" || a.state === "stopped";

/** Text that the search field looks through: name, id, description, and category (so that typing "database" finds all database apps). */
/** Search text: the description in the UI language and the original text, so that keywords in both languages are found. */
export const appSearchText = (a: AppInfo): string => `${a.name} ${a.id} ${appDesc(a)} ${a.desc} ${a.category}`;

/** Memory estimate from the manifest: "~150 MB", "~1.2 GB", or "" when unknown. Only an estimate, not the real size. */
export function ramLabel(mb: number): string {
  if (!Number.isFinite(mb) || mb <= 0) return "";
  return mb >= 1024 ? `~${(mb / 1024).toFixed(1).replace(".", decimalSep())} GB` : `~${Math.round(mb)} MB`;
}

/** Sum of the memory estimates of the running apps. */
export function runningRam(apps: readonly AppInfo[]): number {
  return apps.filter((a) => a.state === "running").reduce((n, a) => n + Math.max(0, a.ram_mb || 0), 0);
}

/** An app from an outside source (not verified) must be reviewed and explicitly approved before it is installed. */
export const needsReview = (a: AppInfo): boolean => !a.verified;

export function canConfirmInstall(a: AppInfo, accepted: boolean, picked: string | null): boolean {
  return !!picked && (!needsReview(a) || accepted);
}

export interface AppInspect {
  id: string;
  name: string;
  verified: boolean;
  source: string;
  env_names: string[];
  services: { name: string; image: string; ports: string[]; volumes: string[] }[];
  policy_errors?: string[];
}

export interface CatalogSource {
  id: string;
  url: string;
  synced: number;
  apps: string[];
  rejected: { file: string; why: string }[];
}

/** Mirrors the Go/Python pattern: only https, no credentials, not a raw IP or localhost. */
const SRC_URL = /^https:\/\/[A-Za-z0-9][A-Za-z0-9.-]{0,100}\.[a-z]{2,}(:[0-9]{1,5})?\/[A-Za-z0-9._~/-]{1,200}$/;
export function validSourceUrl(u: string): boolean {
  if (!SRC_URL.test(u) || u.includes("@") || u.includes("..")) return false;
  const host = u.split("/")[2].split(":")[0];
  return !/^[0-9.]+$/.test(host) && host !== "localhost";
}
