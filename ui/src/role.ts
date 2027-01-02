/** Who is signed in and what they may do. Its own module, so that shared components can read it without the network layer. */

/** What a role can allow. The server decides (internal/core/operator.go); the panel only leaves out what the server would refuse. */
export type Right = "view" | "deploy" | "config" | "env" | "copies" | "hook" | "queue" | "dbBackup" | "dbUsers" | "logins";

/** What a right cannot do without: everything about a site is opened from its page, and a webhook starts a deploy at every push. */
export const NEEDS: Partial<Record<Right, Right>> = { deploy: "view", config: "view", env: "view", copies: "view", queue: "view", hook: "deploy" };
/** What the choice really gives: a right whose condition is off is off as well. */
export const given = (picked: readonly Right[]): Right[] => {
  const holds = (r: Right): boolean => picked.includes(r) && (!NEEDS[r] || holds(NEEDS[r]));
  return picked.filter(holds);
};

/** "admin", "viewer", or "operator" for every role that an admin made; what such a role may do is in `rights`. */
let role = "admin";
let rights: readonly Right[] = [];
let label = { name: "", seed: "" };

export function setRole(r: string, has: readonly Right[] = [], name = "", seed = "") {
  role = r || "admin";
  rights = given(has);
  label = { name, seed };
}
export const getRole = () => role;
export const isOperator = () => role === "operator";
/** The role as roleTitle() (features/roles/model.ts) takes it. */
export const myRole = () => ({ id: role, ...label });
/** Changes with everything that decides what is shown: the panel is drawn again when somebody with another role signs in. */
export const roleKey = () => [role, label.name, label.seed, ...rights].join("|");

/** Whether this account has one of these rights. Read-only sees everything except these two; readonly.ts locks its buttons. */
export const can = (...any: Right[]): boolean => role === "admin" || any.some((r) => (role === "viewer" ? r !== "queue" && r !== "logins" : rights.includes(r)));

/** The pages that a role can open, each with the rights of which it takes one; an empty list is open to all. The first one that opens is the home page. */
const ROLE_PAGES: Record<string, readonly Right[]> = { website: ["view"], database: ["dbBackup", "dbUsers"], keamanan: [], dokumen: [], profil: [] };
export const mayOpen = (page: string, r: string = role): boolean => {
  if (r !== "operator") return page !== "pengguna" || r === "admin";
  const need = Object.hasOwn(ROLE_PAGES, page) ? ROLE_PAGES[page] : null;
  return !!need && (need.length === 0 || can(...need));
};
export const homePage = (): string => (isOperator() ? Object.keys(ROLE_PAGES).find((p) => mayOpen(p))! : "ringkasan");

/** The tabs of a site that take more than seeing it. `publik` is not here: no role can open a site to the internet. */
const TAB_RIGHT: Record<string, Right> = { domain: "config", akses: "config", env: "env", deploy: "deploy", cabang: "copies", rewrite: "config", ssl: "config", halaman: "config", config: "config", antrean: "queue" };
export const mayOpenTab = (tab: string): boolean => (tab === "publik" ? !isOperator() : !Object.hasOwn(TAB_RIGHT, tab) || can(TAB_RIGHT[tab]));
