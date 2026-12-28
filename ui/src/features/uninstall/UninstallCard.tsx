import { useState } from "react";
import { PackageX } from "lucide-react";
import { useT } from "../../i18n";
import { Alert, Card } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { useLanding } from "../ui/useLanding";
import { applyCommand, LEVELS, planCommand, type LevelId } from "./model";

/** The last card in Settings. One choice open at a time; `focus` = arrived through the link #/pengaturan/uninstall. */
export default function UninstallCard({ focus }: { focus: boolean }) {
  const t = useT();
  const [id, setId] = useState<LevelId>(1);
  const l = LEVELS.find((x) => x.id === id)!;
  useLanding("uninstall", focus);
  return (
    <div id="uninstall" className="swap-anchor">
      <Card title={t("system.un.title")} icon={PackageX}>
        <div className="stack">
          <p className="small muted">{t("system.un.intro")}</p>
          <fieldset className="un-pick">
            <legend className="h3">{t("system.un.pick")}</legend>
            {LEVELS.map((x) => (
              <label key={x.id} className="check check-block">
                <input data-read type="radio" name="uninstall-level" checked={x.id === id} onChange={() => setId(x.id)} />
                <span>
                  <strong className="block">{x.title}</strong>
                  <span className="small muted">{x.hint}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="un-lists">
            <section>
              <h3 className="h3">{t("system.un.removed")}</h3>
              <ul className="small bullets">{l.what.map((w) => <li key={w}>{w}</li>)}</ul>
            </section>
            <section>
              <h3 className="h3">{t("system.un.kept")}</h3>
              <ul className="small bullets">{l.keeps.map((w) => <li key={w}>{w}</li>)}</ul>
            </section>
          </div>
          {l.danger && <Alert tone="warn">{t("system.un.l3")}</Alert>}
          <CommandRow label={t("cmd.plan")} cmd={planCommand(id)} />
          <CommandRow label={t("cmd.run")} cmd={applyCommand(id)} />
          <p className="small muted">
            {t("system.un.ts")} <a href="#/sistem/tailscale">{t("system.un.tsLink")}</a>
          </p>
        </div>
      </Card>
    </div>
  );
}
