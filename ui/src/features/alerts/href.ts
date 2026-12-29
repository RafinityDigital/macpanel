import type { AlertItem } from "../../data";

/** An alert about one site or one service opens that one, not the whole list. */
export const alertHref = (a: AlertItem) => {
  if (a.code === "svc.down") return `#/aplikasi/${a.id.slice(4)}`;
  const site = /^(?:site|ssl)-(.+)$/.exec(a.id)?.[1];
  return site && a.link === "#/website" ? `#/website/${site}` : a.link;
};
