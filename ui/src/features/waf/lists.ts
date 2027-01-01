import type { Key } from "../../i18n";

/** One source of known bad addresses. `stale`: no good download for two days. `dropped`: for seven, so it is no longer used. */
export interface ListSource { id: string; used: boolean; count: number; fetched: number; issued: number; stale: boolean; dropped: boolean; error: string; tried: number; credit: string }
/** GET /api/waf/lists. `next`: when the next download is due. */
export interface Lists { on: boolean; sources: ListSource[]; next: number }

/** The names are only there as the credit that the sources ask for. */
export const SOURCES: Record<string, { name: string; desc: Key; href: string }> = {
  spamhaus: { name: "Spamhaus DROP", desc: "lists.spamhaus.d", href: "https://www.spamhaus.org/drop/terms/" },
  cins: { name: "CINS Army", desc: "lists.cins.d", href: "https://cinsscore.com/" },
};
/** A source of a newer server is shown by its id. */
export const sourceName = (id: string): string => (Object.hasOwn(SOURCES, id) ? SOURCES[id].name : id);
