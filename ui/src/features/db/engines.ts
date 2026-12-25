import type { ServiceInfo } from "../../data";
import { t } from "../../i18n";

export type Engine = "mariadb" | "mysql" | "pgsql";
export const ENGINES: Engine[] = ["mariadb", "mysql", "pgsql"];
export const SVC_OF: Record<Engine, string> = { mariadb: "mariadb", mysql: "mysql", pgsql: "postgresql" };
const FALLBACK: Record<Engine, string> = { mariadb: "MariaDB (port 3306)", mysql: "MySQL (port 3307)", pgsql: "PostgreSQL (port 5432)" };

type Svcs = Pick<ServiceInfo, "id" | "label" | "port">[] | undefined;
type States = Pick<ServiceInfo, "id" | "state">[] | undefined;

/** Engine labels from the server (name + active version + port). Versions are no longer hard-coded in the UI. */
export const engineLabels = (svcs: Svcs): Record<Engine, string> => {
  const out = { ...FALLBACK };
  for (const en of ENGINES) {
    const s = svcs?.find((x) => x.id === SVC_OF[en]);
    if (s?.label) out[en] = s.port ? `${s.label} (port ${s.port})` : s.label;
  }
  return out;
};

/** Why an engine cannot be used now. Empty = it can, or its status has not been read yet (no option is closed because of a guess). */
export function engineOff(svcs: States, en: Engine): "" | "stopped" | "not_installed" {
  const s = svcs?.find((x) => x.id === SVC_OF[en])?.state;
  return s === "stopped" || s === "not_installed" ? s : "";
}

/** The initial choice of the form: the first engine that is running. When all are off, an installed one goes first because it only has to be started. */
export const usableEngine = (svcs: States, among: Engine[] = ENGINES): Engine =>
  among.find((en) => !engineOff(svcs, en)) ?? among.find((en) => engineOff(svcs, en) === "stopped") ?? among[0];

/** Text of one option in the <select>, with the reason when it cannot be chosen. */
export function engineOption(svcs: ServiceInfo[] | undefined, en: Engine): string {
  const off = engineOff(svcs, en);
  return engineLabels(svcs)[en] + (off ? ` · ${t(`svc.state.${off}`)}` : "");
}
