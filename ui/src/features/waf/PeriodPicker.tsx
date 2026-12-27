import { useT } from "../../i18n";
import { PERIODS, periodLabel, type Period } from "./model";

export function PeriodPicker({ value, onChange }: { value: Period; onChange: (d: Period) => void }) {
  const t = useT();
  return (
    <div className="seg" role="group" aria-label={t("waf.period")}>
      {PERIODS.map((d) => (
        <button key={d} type="button" aria-pressed={value === d} className={value === d ? "on" : undefined} onClick={() => onChange(d)}>{periodLabel(d)}</button>
      ))}
    </div>
  );
}
