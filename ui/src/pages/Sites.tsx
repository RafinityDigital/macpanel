import { useState } from "react";
import { PageNote } from "../features/manage/PageNote";
import { SiteDetail } from "../features/sites/SiteDetail";
import { SiteList } from "../features/sites/SiteList";
import { useExpire } from "../features/ui/useExpire";
import { useT } from "../i18n";

export default function Sites({ sub }: { sub: string }) {
  const t = useT();
  // Hasil "Tambah situs" ikut pindah ke halaman situs yang baru. Tanpa ini pengguna mendarat di sana tanpa tahu nama databasenya dan di mana kata sandinya.
  const [made, setMade] = useState<{ name: string; db: string; git: boolean } | null>(null);
  useExpire(made, () => setMade(null));
  if (!sub) return <SiteList onMade={(name, db, from) => setMade({ name, db: db ?? "", git: from === "git" })} />;
  const mine = made?.name === sub ? made : null;
  const note = !mine
    ? null
    : mine.db
      ? { tone: "ok" as const, text: t("dev.site.madeDb", { name: sub, db: mine.db }), link: { href: "#/database", text: t("nav.databases") } }
      : { tone: "ok" as const, text: t(mine.git ? "src.g.made" : "dev.site.made", { name: sub }) };
  // key: pindah situs (gandakan, pencarian global) memasang ulang semuanya. Tanpa ini formulir situs lama tetap terisi dan "Simpan" menulisnya ke situs baru.
  return <SiteDetail key={sub} name={sub} start={mine?.git ? "deploy" : undefined} notice={<PageNote note={note} onClose={() => setMade(null)} />} />;
}
