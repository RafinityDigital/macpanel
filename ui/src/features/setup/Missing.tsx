import { Download } from "lucide-react";
import { useT } from "../../i18n";
import { Card, EmptyState } from "../../ui";
import { PARTS, PART_OF_SVC, useInstalling, type Part } from "./model";

/** The "Install ..." action for EmptyState; the button is disabled while its job runs. */
export function useInstallAction(open: (p: Part) => void) {
  const t = useT();
  const installing = useInstalling();
  return (part: Part, name: string) => ({ label: installing(part) ? t("setup.in.running") : t("setup.go.install", { name }), icon: Download, disabled: installing(part), onClick: () => open(part) });
}

const ENGINES = ["mariadb", "mysql", "pgsql"] as const;

/** Install button in a row of the Apps page. */
export function InstallButton({ svc, label, onPick }: { svc: string; label: string; onPick: (p: Part) => void }) {
  const t = useT();
  const installing = useInstalling();
  const part = PART_OF_SVC[svc];
  if (!part) return null;
  return (
    <button type="button" className="btn btn-sm" disabled={installing(part)} onClick={() => onPick(part)}>
      <Download size={16} aria-hidden="true" /> {t(installing(part) ? "setup.in.running" : "apps.install")}
      <span className="sr"> {label}</span>
    </button>
  );
}

/** No database engine at all: choose one here instead of showing three empty cards that say the same. */
export function EnginePicker({ labels, onPick }: { labels: Record<(typeof ENGINES)[number], string>; onPick: (p: Part) => void }) {
  const t = useT();
  const installing = useInstalling();
  return (
    <Card title={t("setup.pick.title")}>
      <p className="small muted">{t("setup.pick.desc")}</p>
      <ul className="setup-list">
        {ENGINES.map((en, i) => {
          const name = labels[en].split(" (")[0];
          return (
            <li key={en} className="setup-row">
              <div>
                <p className="setup-name"><strong>{name}</strong></p>
                <p className="small muted">{t(`setup.pick.${en}`)}</p>
              </div>
              <button type="button" className={`btn ${i === 0 ? "btn-primary" : ""}`} disabled={installing(en)} onClick={() => onPick(en)}>
                <Download size={18} aria-hidden="true" />
                {installing(en) ? t("setup.in.running") : t("apps.install")}
                <span className="sr"> {name}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

/** Card for one part that is not installed (Redis on the Databases page, mise on Runtimes). */
export function MissingPart({ part, title, desc, heading, onPick }: { part: Part; title: string; desc: string; heading: string; onPick: (p: Part) => void }) {
  const action = useInstallAction(onPick);
  return (
    <div id={part} className="swap-anchor">
      <Card title={heading}>
        <EmptyState kind="off" compact title={title} desc={desc} action={action(part, PARTS[part])} />
      </Card>
    </div>
  );
}
