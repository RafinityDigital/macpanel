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
  const [made, setMade] = useState<{ name: string; db: string; from?: "git" | "app" } | null>(null);
  useExpire(made, () => setMade(null));
  if (!sub) return <SiteList onMade={(name, db, from) => setMade({ name, db: db ?? "", from })} />;
  const mine = made?.name === sub ? made : null;
  const ok = (key: string) => ({ tone: "ok" as const, text: t(key, { name: sub }) });
  const note = !mine
    ? null
    : mine.from === "app"
      ? ok(mine.db ? "src.app.madeDb" : "src.app.made")
      : mine.db
        ? { tone: "ok" as const, text: t("dev.site.madeDb", { name: sub, db: mine.db }), link: { href: "#/database", text: t("nav.databases") } }
        : ok(mine.from === "git" ? "src.g.made" : "dev.site.made");
  // key: another site (duplicate, global search) mounts everything again. Without it the old site's form stays filled in and "Save" writes it to the new site.
  return <SiteDetail key={`${sub}/${tab ?? ""}`} name={sub} start={tab || (mine?.from === "git" ? "deploy" : undefined)} notice={<PageNote note={note} onClose={() => setMade(null)} />} />;
}
