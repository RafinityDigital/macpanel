import type { BodySite } from "./body";

/** For tests: a site that is not open to the internet. */
export const BODY: BodySite = {
  running: true, why: "", limit: 131072, rules: "4.25.1", more: false, found: [], skipped: { big: 0, fields: 0, busy: 0, encoded: 0 },
  site: { site: "toko", mode: "log", chosen: false, public: false, profile: "common", allow: [], logged: 0 },
};
