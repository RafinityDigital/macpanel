import type { ServiceInfo } from "../../data";
import { t } from "../../i18n";

export type Engine = "mariadb" | "mysql" | "pgsql";
export const ENGINES: Engine[] = ["mariadb", "mysql", "pgsql"];
export const SVC_OF: Record<Engine, string> = { mariadb: "mariadb", mysql: "mysql", pgsql: "postgresql" };
const FALLBACK: Record<Engine, string> = { mariadb: "MariaDB (port 3306)", mysql: "MySQL (port 3307)", pgsql: "PostgreSQL (port 5432)" };

type Svcs = Pick<ServiceInfo, "id" | "label" | "port">[] | undefined;
type States = Pick<ServiceInfo, "id" | "state">[] | undefined;

/** Label mesin dari server (nama + versi aktif + port). Versi tidak lagi tertulis tetap di UI. */
export const engineLabels = (svcs: Svcs): Record<Engine, string> => {
  const out = { ...FALLBACK };
  for (const en of ENGINES) {
    const s = svcs?.find((x) => x.id === SVC_OF[en]);
    if (s?.label) out[en] = s.port ? `${s.label} (port ${s.port})` : s.label;
  }
  return out;
};

/** Alasan sebuah mesin tidak bisa dipakai sekarang. Kosong = bisa, atau statusnya belum terbaca (tidak menutup pilihan karena menebak). */
export function engineOff(svcs: States, en: Engine): "" | "stopped" | "not_installed" {
  const s = svcs?.find((x) => x.id === SVC_OF[en])?.state;
  return s === "stopped" || s === "not_installed" ? s : "";
}

/** Pilihan awal formulir: mesin pertama yang berjalan. Bila semuanya mati, yang sudah terpasang didahulukan karena tinggal dinyalakan. */
export const usableEngine = (svcs: States, among: Engine[] = ENGINES): Engine =>
  among.find((en) => !engineOff(svcs, en)) ?? among.find((en) => engineOff(svcs, en) === "stopped") ?? among[0];

/** Teks satu pilihan di <select>, dengan alasannya bila tidak bisa dipilih. */
export function engineOption(svcs: ServiceInfo[] | undefined, en: Engine): string {
  const off = engineOff(svcs, en);
  return engineLabels(svcs)[en] + (off ? ` · ${t(`svc.state.${off}`)}` : "");
}
