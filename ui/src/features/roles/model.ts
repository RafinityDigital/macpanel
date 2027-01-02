import { Database, Globe, History, type LucideIcon } from "lucide-react";
import type { PostUrl } from "../../api.gen";
import { t, type Key } from "../../i18n";

// PROTOTYPE: these routes are not on the server yet, so api.gen.ts does not know them. Once `make gen-api` has them, the casts go and get()/post() check the paths.
export const ROLES = "/api/roles" as string as "/api/accounts"; // a path that both get() and post() know
export const rolePath = (id: string, act: "" | "/enable" | "/disable" | "/remove" = "") => `/api/roles/${id}${act}` as PostUrl;

export type Right = "view" | "deploy" | "config" | "env" | "copies" | "hook" | "queue" | "dbBackup" | "dbUsers" | "logins";
export interface RoleUser { name: string; display_name: string }
/** `fixed`: built in, cannot be changed. `on`: accounts that use it can sign in. */
export interface Role { id: string; name: string; desc: string; on: boolean; fixed: boolean; rights: Right[]; users: RoleUser[] }

/** `risky`: can harm more than the site it is meant for; its explanation says how. The icons are those of the same pages in the menu. */
export const GROUPS: { id: string; title: Key; icon: LucideIcon; rights: { id: Right; risky?: boolean }[] }[] = [
  { id: "site", title: "nav.websites", icon: Globe, rights: [{ id: "view" }, { id: "deploy", risky: true }, { id: "config", risky: true }, { id: "env", risky: true }, { id: "copies" }, { id: "hook" }, { id: "queue" }] },
  { id: "db", title: "nav.databases", icon: Database, rights: [{ id: "dbBackup" }, { id: "dbUsers" }] },
  { id: "activity", title: "nav.activity", icon: History, rights: [{ id: "logins" }] },
];
const ids = (group: string) => GROUPS.find((g) => g.id === group)!.rights.map((r) => r.id);
const SITE = ids("site");
const DB = ids("db");

/** What a right cannot do without: everything about a site is opened from its page, and a webhook starts a deploy at every push. */
export const NEEDS: Partial<Record<Right, Right>> = { deploy: "view", config: "view", env: "view", copies: "view", queue: "view", hook: "deploy" };
/** What the choice really gives: a right whose condition is off is off as well. */
export const given = (picked: readonly Right[]): Right[] => {
  const holds = (r: Right): boolean => picked.includes(r) && (!NEEDS[r] || holds(NEEDS[r]));
  return picked.filter(holds);
};
export const sameRights = (a: readonly Right[], b: readonly Right[]) => [...a].sort().join() === [...b].sort().join();

export const LIST = "#/pengguna/peran";
/** The form of a new role. Its own word and not #/pengguna/peran/<something>, because a role may be called anything. `from`: the role it starts from. */
export const newRole = (from = "") => `#/pengguna/peran-baru${from && `/${from}`}`;
/** Nobody starts from Admin: what makes it an admin cannot be given to another role. */
export const copyable = (roles: readonly Role[]) => roles.filter((r) => r.id !== "admin");

export const MAX_NAME = 32;
export const roleTitle = (r: Pick<Role, "id" | "name">) => (r.id === "admin" ? t("role.admin") : r.id === "viewer" ? t("role.viewer") : r.name);
export const roleDesc = (r: Role) => (r.fixed ? t(`roles.d.${r.id}`) : r.desc);
export const nameTaken = (name: string, roles: readonly Role[], own = "") => roles.some((r) => r.id !== own && roleTitle(r).toLowerCase() === name.trim().toLowerCase());
export const userName = (u: RoleUser) => u.display_name || u.name;

/** Sites and databases are chosen per account, except for the two roles that see everything. */
export const picksAccess = (id: string) => id !== "admin" && id !== "viewer";
/** Which of the two lists an account with this role has to fill in. A role that is not known (yet) gets both. */
export const needs = (r?: Role) => ({ sites: !r || r.rights.some((x) => SITE.includes(x)), dbs: !r || r.rights.some((x) => DB.includes(x)) });
