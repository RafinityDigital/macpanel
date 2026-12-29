import { Check, Copy, Download, ExternalLink, Info } from "lucide-react";
import { useT } from "../../i18n";
import { fmtTime, get } from "../../api";
import { Card, State, useLoad } from "../../ui";
import { useCopy } from "../ui/CommandRow";
import { useLanding } from "../ui/useLanding";

// Icons: Copy/Check = copy the version, Download = the Updates page (same as its menu item), ExternalLink = opens in a new tab.

export const REPO = "https://github.com/RafinityDigital/macpanel";
const LINKS = [
  { key: "settings.about.changes", href: `${REPO}/blob/main/CHANGELOG.md` },
  { key: "settings.about.license", href: `${REPO}/blob/main/LICENSE` },
];

/** The installed version, mainly to copy into a bug report. `focus` = opened from the version at the bottom of the side menu. */
export default function AboutCard({ focus }: { focus: boolean }) {
  const t = useT();
  const q = useLoad(() => get<{ version?: string; commit?: string; built?: number }>("/api/settings"));
  const { state, copy } = useCopy();
  useLanding("tentang", focus);
  const { version = "dev", commit = "", built = 0 } = q.data ?? {};
  return (
    <div id="tentang" className="swap-anchor">
      <Card title={t("settings.about.title")} icon={Info}>
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
          <div className="stack">
            <dl className="kv">
              <div className="kv-row">
                <dt>{t("settings.about.version")}</dt>
                <dd className="mono"><a className="row-link" href="#/pembaruan/macpanel">{version}</a></dd>
                <button data-read type="button" className="btn btn-sm" onClick={() => void copy(`MacPanel ${version}${commit && ` (commit ${commit})`}`)}>
                  {state === "ok" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
                  {t(state === "ok" ? "cmd.copied" : "cmd.copy")}
                  <span className="sr"> {t("settings.about.version")}</span>
                </button>
              </div>
              {commit && <div className="kv-row"><dt>{t("settings.about.commit")}</dt><dd className="mono">{commit}</dd></div>}
              {built > 0 && <div className="kv-row"><dt>{t("settings.about.built")}</dt><dd>{fmtTime(built)}</dd></div>}
            </dl>
            <p className={state === "fail" ? "small" : "sr"} role="status">{state === "ok" ? t("cmd.copied") : state === "fail" ? t("system.clipFail") : ""}</p>
            {version === "dev" && <p className="small muted">{t("settings.about.dev")}</p>}
            <div className="row">
              <a className="btn" href="#/pembaruan"><Download size={18} aria-hidden="true" /> {t("settings.about.updates")}</a>
              {LINKS.map((l) => (
                <a key={l.key} className="btn" href={l.href} target="_blank" rel="noopener noreferrer">
                  <ExternalLink size={18} aria-hidden="true" /> {t(l.key)}
                  <span className="sr"> {t("dev.sd.newTab")}</span>
                </a>
              ))}
            </div>
          </div>
        </State>
      </Card>
    </div>
  );
}
