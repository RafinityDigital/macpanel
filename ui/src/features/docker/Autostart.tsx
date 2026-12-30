import { Card } from "../../ui";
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
  return (
    <Card
      title={<span id="docker-auto">{t("dev.docker.auto.title")}</span>}
      action={
        <button type="button" role="switch" aria-checked={on === true} aria-labelledby="docker-auto" aria-describedby="docker-auto-d" disabled={on === null || busy} className={`switch ${on ? "on" : ""}`} onClick={() => onChange(!on)}>
          <span className="switch-knob" />
        </button>
      }
    >
      <p id="docker-auto-d" className="small muted">{t("dev.docker.auto.hint")}</p>
      {on === null && <p className="small muted">{t("manage.dk.autoUnknown")}</p>}
    </Card>
  );
}
