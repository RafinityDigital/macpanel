import { Shield } from "lucide-react";
import { useT } from "../../i18n";

/** Button that protects one cleanup entry or removes its protection. The status is written as text and aria-pressed, not only as a color. */
export function ProtectButton({ label, on, disabled, onToggle }: { label: string; on: boolean; disabled?: boolean; onToggle: () => void }) {
  const t = useT();
  return (
    <button type="button" className="btn btn-sm prot" aria-pressed={on} disabled={disabled} onClick={onToggle} aria-label={t(on ? "system.cl.unprotect" : "system.cl.protect", { label })} title={on ? t("system.cl.protNote") : undefined}>
      <Shield aria-hidden="true" size={14} /> {on ? t("system.cl.prot.on") : t("system.cl.prot.off")}
    </button>
  );
}
