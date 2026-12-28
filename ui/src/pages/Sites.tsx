import { useState } from "react";
import { PageNote } from "../features/manage/PageNote";
import { SiteDetail } from "../features/sites/SiteDetail";
import { SiteList } from "../features/sites/SiteList";
import { useExpire } from "../features/ui/useExpire";
import { useT } from "../i18n";

/** `tab`: from an address such as #/website/shop/log, which error pages and the statistics link to. */
export default function Sites({ sub, tab }: { sub: string; tab?: string }) {
  const t = useT();
  // The result of "Add site" moves along to the new site's page. Without it the user lands there not knowing the database name or where its password is.
  const [made, setMade] = useState<{ name: string; db: string; git: boolean } | null>(null);
  useExpire(made, () => setMade(null));
  if (!sub) return <SiteList onMade={(name, db, from) => setMade({ name, db: db ?? "", git: from === "git" })} />;
  const mine = made?.name === sub ? made : null;
  const note = !mine
    ? null
    : mine.db
      ? { tone: "ok" as const, text: t("dev.site.madeDb", { name: sub, db: mine.db }), link: { href: "#/database", text: t("nav.databases") } }
      : { tone: "ok" as const, text: t(mine.git ? "src.g.made" : "dev.site.made", { name: sub }) };
  // key: another site (duplicate, global search) mounts everything again. Without it the old site's form stays filled in and "Save" writes it to the new site.
  return <SiteDetail key={`${sub}/${tab ?? ""}`} name={sub} start={tab || (mine?.git ? "deploy" : undefined)} notice={<PageNote note={note} onClose={() => setMade(null)} />} />;
}
