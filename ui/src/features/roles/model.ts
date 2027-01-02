import { Database, Globe, History, type LucideIcon } from "lucide-react";
import type { PostUrl } from "../../api.gen";
import { LOCALES, t, type Key } from "../../i18n";
import type { Right } from "../../role";

export { given, NEEDS, type Right } from "../../role";

// PROTOTYPE: these routes are not on the server yet, so api.gen.ts does not know them. Once `make gen-api` has them, the casts go and get()/post() check the paths.
export const ROLES = "/api/roles" as string as "/api/accounts"; // a path that both get() and post() know
export const rolePath = (id: string, act: "" | "/enable" | "/disable" | "/remove" = "") => `/api/roles/${id}${act}` as PostUrl;

export interface RoleUser { name: string; display_name: string }
/** `fixed`: built in, cannot be changed. `on`: accounts that use it can sign in. `seed`: one of the example roles that the panel comes with, else ""; its name and
 *  description are empty until an admin changes them, and then come from the dictionary. */
export interface Role { id: string; seed: string; name: string; desc: string; on: boolean; fixed: boolean; rights: Right[]; users: RoleUser[] }

/** `risky`: can harm more than the site it is meant for; its explanation says how. The icons are those of the same pages in the menu. */
export const GROUPS: { id: string; title: Key; icon: LucideIcon; rights: { id: Right; risky?: boolean }[] }[] = [
  { id: "site", title: "nav.websites", icon: Globe, rights: [{ id: "view" }, { id: "deploy", risky: true }, { id: "config", risky: true }, { id: "env", risky: true }, { id: "copies" }, { id: "hook" }, { id: "queue" }] },
  { id: "db", title: "nav.databases", icon: Database, rights: [{ id: "dbBackup" }, { id: "dbUsers" }] },
  { id: "activity", title: "nav.activity", icon: History, rights: [{ id: "logins" }] },
];
const ids = (group: string) => GROUPS.find((g) => g.id === group)!.rights.map((r) => r.id);
const SITE = ids("site");
const DB = ids("db");

export const sameRights = (a: readonly Right[], b: readonly Right[]) => [...a].sort().join() === [...b].sort().join();

export const LIST = "#/pengguna/peran";
/** The form of a new role. Its own word and not #/pengguna/peran/<something>, because a role may be called anything. `from`: the role it starts from. */
export const newRole = (from = "") => `#/pengguna/peran-baru${from && `/${from}`}`;
/** Nobody starts from Admin: what makes it an admin cannot be given to another role. */
export const copyable = (roles: readonly Role[]) => roles.filter((r) => r.id !== "admin");

export const MAX_NAME = 32;
/** The example roles: what the dictionary has for them. */
const SEEDS = ["manager", "deploy"];
const isSeed = (seed: string) => SEEDS.includes(seed);
const titleKey = (r: Pick<Role, "id" | "name" | "seed">): Key => (r.id === "admin" || r.id === "viewer" ? `role.${r.id}` : r.name ? "" : isSeed(r.seed) ? `roles.seed.${r.seed}` : "role.operator");
export const roleTitle = (r: Pick<Role, "id" | "name" | "seed">) => { const k = titleKey(r); return k ? t(k) : r.name; };
/** What an example role says about itself as long as nobody wrote something else; "" for a role that an admin made. */
export const seedDesc = (r?: Pick<Role, "seed">) => (r && isSeed(r.seed) ? t(`roles.seed.${r.seed}.d`) : "");
export const roleDesc = (r: Role) => (r.fixed ? t(`roles.d.${r.id}`) : r.desc || seedDesc(r));

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
const inEvery = (k: Key) => Object.values(LOCALES).map((l) => l.messages[k]);
/** Why a name cannot be used; "" = it is free. "taken": another role is called that. "kept": a word of the panel itself, or the name of such a role in the other
 *  language, where somebody else would read the same name twice. The server refuses the same names. */
export function nameBad(name: string, roles: readonly Role[], own = ""): "" | "taken" | "kept" {
  const others = roles.filter((r) => r.id !== own);
  if (others.some((r) => same(roleTitle(r), name))) return "taken";
  return ["viewer", ...["role.operator", ...others.map(titleKey).filter(Boolean)].flatMap(inEvery)].some((x) => same(x, name)) ? "kept" : "";
}
export const userName = (u: RoleUser) => u.display_name || u.name;

/** Sites and databases are chosen per account, except for the two roles that see everything. */
export const picksAccess = (id: string) => id !== "admin" && id !== "viewer";
/** Which of the two lists an account with this role has to fill in. A role that is not known (yet) gets both. */
export const needs = (r?: Role) => ({ sites: !r || r.rights.some((x) => SITE.includes(x)), dbs: !r || r.rights.some((x) => DB.includes(x)) });
