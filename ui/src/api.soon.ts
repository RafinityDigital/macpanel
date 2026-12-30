// TEMPORARY: routes of 1.14.0 that `make gen-api` does not know yet, because their Go code is written in another branch.
// Once that is merged and api.gen.ts names them: delete this file and the two types that api.ts takes from it. No page has to change.

export type SoonGet = `/api/waf/events?days=${number}` | "/api/public/emergency" | `/api/sites/${string}/public/check`;

export type SoonPost = "/api/waf/auto" | "/api/waf/auto/release" | "/api/public/emergency" | `/api/sites/${string}/waf/test` | `/api/sites/${string}/public/auth`;
