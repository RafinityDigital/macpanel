import type { ReactNode } from "react";
import { Container } from "lucide-react";
import { useT } from "../../i18n";
import { EmptyState } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import type { AppProxy } from "./model";

/** 5 baris per halaman: kartu tetap pendek walau ada puluhan proyek Compose. */
export const APP_PROXY_PAGE = 5;

/** Daftar aplikasi Docker yang terdeteksi di mesin (katalog terpasang + proyek Compose berjalan), dengan cari dan halaman.
 *  `docker === false` berarti Docker mati, jadi tidak ada yang bisa dideteksi: katakan itu, jangan tampilkan daftar kosong tanpa sebab. */
export default function AppProxyList({ apps, docker, row }: { apps: readonly AppProxy[]; docker?: boolean; row: (a: AppProxy) => ReactNode }) {
  const t = useT();
  const lv = useListView(apps, (a) => `${a.name} ${a.id} ${(a.services ?? []).join(" ")}`, APP_PROXY_PAGE);
  if (apps.length === 0)
    return docker === false ? (
      <EmptyState kind="off" compact icon={Container} title={t("empty.dockerOff.t")} desc={t("warp.apps.dockerOff")} action={{ label: t("empty.sysdk.open"), href: "#/docker" }} />
    ) : (
      <EmptyState kind="start" compact icon={Container} title={t("empty.warpApps.t")} desc={t("warp.apps.empty")} />
    );
  return (
    <>
      <ListSearch lv={lv} label={t("warp.apps.search")} minItems={APP_PROXY_PAGE + 1} />
      {lv.filteredCount === 0 ? <ListEmpty lv={lv} compact /> : <ul className="list">{lv.view.rows.map(row)}</ul>}
      <Pager lv={lv} />
    </>
  );
}
