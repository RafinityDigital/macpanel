import { setCsrf, setRole } from "./api";
import type { Right } from "./role";
import { isLang, setLang, setTld } from "./i18n";
import { setMe } from "./features/profile/avatar";

/** Response of GET /api/me. */
export interface MeResp { user: string; csrf?: string; role?: string; /** of a role that an admin made; `role` is "operator" then */ role_name?: string; role_seed?: string; rights?: Right[]; must_change?: boolean; display_name?: string; avatar?: string; lang?: string; tld?: string }

/** Applies /api/me to all global stores: used when the page is opened AND after sign-in, so that the two never differ (the sign-in path used to forget
 *  name/avatar, so the profile showed "?" until a reload). */
export function applyMe(r: MeResp): { role: string; mustChange: boolean } {
  if (r.lang && isLang(r.lang)) setLang(r.lang);
  setTld(r.tld);
  setMe({ user: r.user, display_name: r.display_name ?? "", avatar: r.avatar ?? "" });
  if (r.csrf) setCsrf(r.csrf);
  const role = r.role ?? "admin";
  setRole(role, r.rights, r.role_name, r.role_seed);
  return { role, mustChange: !!r.must_change };
}

/** After signing out: forget the profile of the previous account, so that the next account never sees the old name. */
export function clearMe() {
  setMe({ user: "", display_name: "", avatar: "" });
}
