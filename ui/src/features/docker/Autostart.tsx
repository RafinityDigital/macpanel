import { Power } from "lucide-react";
import { Card, Chip } from "../../ui";
import { useT } from "../../i18n";

interface Props {
  /** null = the status has not been read yet. */
  on: boolean | null;
  busy: boolean;
  onChange: (next: boolean) => void;
}

/** Switch: Docker (Colima) comes up by itself when the Mac starts. It does not start or stop Docker now. */
export function Autostart({ on, busy, onChange }: Props) {
  const t = useT();
  const id = "docker-autostart";
  return (
    <Card title={t("dev.docker.auto.title")} action={on === null ? null : <Chip tone={on ? "ok" : "mute"}>{on ? t("dev.docker.auto.on") : t("dev.docker.auto.off")}</Chip>}>
      <p className="small muted">{t("dev.docker.auto.hint")}</p>
      <label className="check" htmlFor={id}>
        <input id={id} type="checkbox" checked={on === true} disabled={on === null || busy} onChange={(e) => onChange(e.target.checked)} />
        <Power size={18} aria-hidden="true" />
        {t("dev.docker.auto.label")}
      </label>
      {on === null && <p className="small muted">{t("manage.dk.autoUnknown")}</p>}
    </Card>
  );
}
