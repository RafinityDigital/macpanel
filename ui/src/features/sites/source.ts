import { get } from "../../api";
import { trackJob, type TrackedJob } from "../../jobs";

/** One folder from GET /api/sites/folders, as recognised by cli/labcli/detect.py. */
export interface FolderRow {
  path: string;
  dir: string;
  name: string;
  kind: "laravel" | "wordpress" | "php" | "static" | "build" | "app" | "empty" | "unknown";
  /** "" = nothing that can be served as is; the user has to choose. */
  mode: "" | "php" | "statis";
  root: string;
  roots: string[];
  need: string;
  php: string;
  usable: boolean;
}
export interface KeptFolder { id: string; name: string; at: number; kb: number }
export interface Folders { folders: FolderRow[]; more: number; replaced: KeptFolder[] }

export interface KeyInfo { exists: boolean; key: string; own: boolean }
/** `official`: whether the fingerprint matches the one the provider publishes; null when we have nothing to compare with. */
export interface HostInfo { host: string; known: boolean; type: string; fingerprint: string; official: boolean | null }

export const readFolders = () => get<Folders>("/api/sites/folders");

// Same rules as gitHTTPS, gitSSH and gitSecret in internal/sites/source.go (kept in step by cli/tests/test_go_contract.py).
const HOST = "[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?";
const HTTPS = new RegExp(`^https://(${HOST})(?::[0-9]{1,5})?/([A-Za-z0-9._~][A-Za-z0-9._~/-]{0,250})$`);
const SSH = new RegExp(`^git@(${HOST}):([A-Za-z0-9._~/][A-Za-z0-9._~/-]{0,250})$`);
const SECRET = /^[a-z+]+:\/\/[^/]*@|[?&#]/i;

export type GitUrl = { kind: "empty" | "bad" | "secret" } | { kind: "https" | "ssh"; host: string; path: string };

/** What the address field holds. "secret" is caught here so a token never leaves the browser. */
export function parseGitUrl(url: string): GitUrl {
  if (!url) return { kind: "empty" };
  if (SECRET.test(url)) return { kind: "secret" };
  const m = HTTPS.exec(url) ?? SSH.exec(url);
  if (!m || url.includes("..")) return { kind: "bad" };
  return { kind: url.startsWith("https") ? "https" : "ssh", host: m[1].toLowerCase(), path: m[2].replace(/^\/+|\/+$/g, "") };
}

/** A valid site name made from a folder or repository name; "" when nothing usable is left. */
export function siteNameFrom(path: string): string {
  const last = path.replace(/\/+$/, "").replace(/\.git$/, "").split("/").pop() ?? "";
  return last.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 30).replace(/^-+|-+$/g, "");
}

/** The provider's own page for adding a deploy key, when we know where it is. */
export function keyPage(host: string, path: string): string {
  const repo = path.replace(/\.git$/, "");
  if (!/^[^/]+\/.+/.test(repo)) return "";
  if (host === "github.com") return `https://github.com/${repo}/settings/keys/new`;
  if (host === "gitlab.com") return `https://gitlab.com/${repo}/-/settings/repository`;
  return "";
}

/** Path sent to the server for a served folder inside a project. */
export const servedPath = (dir: string, root: string): string => (root === "." || root === "" ? dir : `${dir}/${root}`);

/** Follow a background job to its end. It also shows up in the job tray, so closing the dialog loses nothing. */
export const finished = (id: number, label: string): Promise<TrackedJob> => new Promise((done) => trackJob(id, label, done));
