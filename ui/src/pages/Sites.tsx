import { SiteDetail } from "../features/sites/SiteDetail";
import { SiteList } from "../features/sites/SiteList";

export default function Sites({ sub }: { sub: string }) {
  // key: pindah situs (gandakan, pencarian global) memasang ulang semuanya. Tanpa ini formulir situs lama tetap terisi dan "Simpan" menulisnya ke situs baru.
  return sub ? <SiteDetail key={sub} name={sub} /> : <SiteList />;
}
