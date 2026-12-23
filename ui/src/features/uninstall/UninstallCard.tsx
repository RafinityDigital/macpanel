import { useEffect, useState } from "react";
import { PackageX } from "lucide-react";
import { useT } from "../../i18n";
import { Alert, Card } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { applyCommand, LEVELS, planCommand, type LevelId } from "./model";

/** Kartu terakhir di Pengaturan. Satu pilihan dibuka sekaligus; `focus` = datang dari tautan #/pengaturan/uninstall. */
export default function UninstallCard({ focus }: { focus: boolean }) {
  const t = useT();
  const [id, setId] = useState<LevelId>(1);
  const l = LEVELS.find((x) => x.id === id)!;
  useEffect(() => {
    if (!focus) return;
    const go = () => document.getElementById("uninstall")?.scrollIntoView?.({ block: "start" });
    go();
    // Kartu di atasnya masih memuat dan mendorong kartu ini turun: ikuti sebentar, dan berhenti begitu pengguna menggulir sendiri.
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(go);
    ro.observe(document.body);
    const stop = () => ro.disconnect();
    const timer = window.setTimeout(stop, 2000);
    const evs = ["wheel", "touchstart", "keydown", "pointerdown"] as const;
    evs.forEach((e) => addEventListener(e, stop, { once: true, passive: true }));
    return () => {
      stop();
      window.clearTimeout(timer);
      evs.forEach((e) => removeEventListener(e, stop));
    };
  }, [focus]);
  return (
    <div id="uninstall" className="swap-anchor">
      <Card title={t("system.un.title")} icon={PackageX}>
        <div className="stack">
          <p className="small muted">{t("system.un.intro")}</p>
          <fieldset className="un-pick">
            <legend className="h3">{t("system.un.pick")}</legend>
            {LEVELS.map((x) => (
              <label key={x.id} className="check check-block">
                <input type="radio" name="uninstall-level" checked={x.id === id} onChange={() => setId(x.id)} />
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
