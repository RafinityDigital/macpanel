import { PackageX, Terminal, TriangleAlert, Waypoints } from "lucide-react";
import { Card, Chip } from "../../ui";
import { useT } from "../../i18n";
import { CommandRow } from "../ui/CommandRow";
import { applyCommand, LEVELS, planCommand, TAILSCALE } from "./model";

// Ikon Terminal: perintah dijalankan di terminal, bukan oleh panel. TriangleAlert hanya pada tingkat yang menghapus data. PackageX = melepas panel, Waypoints = tailnet.

export default function UninstallGuide() {
  const t = useT();
  return (
    <div className="stack-l">
      <Card title={t("system.un.title")} icon={PackageX}>
        <p className="small muted">
          {t("system.un.i1")} <span className="mono">--apply</span> {t("system.un.i2")}
        </p>
        <p className="small muted">
          {t("system.un.i3")}
        </p>
      </Card>
      {LEVELS.map((l) => (
        <Card
          key={l.id}
          icon={l.danger ? TriangleAlert : Terminal}
          title={
            <>
              {t("system.un.level", { id: l.id, title: l.title })}
              {l.danger && <Chip tone="bad">{t("system.un.deletes")}</Chip>}
            </>
          }
        >
          <p className="small"><strong>{t("system.un.removed")}</strong></p>
          <ul className="small bullets">{l.what.map((w) => <li key={w}>{w}</li>)}</ul>
          <p className="small muted">{l.keeps}</p>
          <CommandRow label={t("system.un.step1")} cmd={planCommand(l.id)} />
          <CommandRow label={t("system.un.step2")} cmd={applyCommand(l.id)} />
          {l.danger && <p className="callout">{t("system.un.l3")}</p>}
        </Card>
      ))}
      <Card title={t("system.un.tsTitle")} icon={Waypoints}>
        <p className="small muted">{t("system.un.ts1")} <span className="mono">sudo</span> {t("system.un.ts2")}</p>
        <CommandRow label={t("system.un.tsPlan")} cmd={TAILSCALE.installPlan} />
        <CommandRow label={t("system.un.tsRun")} cmd={TAILSCALE.installApply} />
        <CommandRow label={t("system.un.tsLogin")} cmd={TAILSCALE.loginCmd} />
        <CommandRow label={t("system.un.tsStatus")} cmd={TAILSCALE.statusCmd} />
        <hr className="sep" />
        <h3 className="h3 row">
          <TriangleAlert size={18} aria-hidden="true" /> {t("system.un.rmTitle")} <Chip tone="bad">{t("system.un.rmChip")}</Chip>
        </h3>
        <ul className="small bullets">{TAILSCALE.removeWarn.map((w) => <li key={w}>{w}</li>)}</ul>
        <CommandRow label={t("system.un.rmPlan")} cmd={TAILSCALE.removePlan} />
        <CommandRow label={t("system.un.rmRun")} cmd={TAILSCALE.removeApply} />
      </Card>
    </div>
  );
}
