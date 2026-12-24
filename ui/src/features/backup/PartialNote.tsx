import { useT } from "../../i18n";
import { Chip } from "../../ui";

const ENGINE: Record<string, string> = { pgsql: "PostgreSQL", mysql: "MySQL", mariadb: "MariaDB" };

/** Backup sebagian: menyebut database yang tidak ikut karena tidak bisa di-dump (biasanya sedang dihentikan). Tidak tampil untuk backup lengkap. */
export function PartialNote({ skipped }: { skipped?: readonly string[] | null }) {
  const t = useT();
  if (!skipped?.length) return null;
  return (
    <span className="loc-cell small">
      <Chip tone="warn">{t("ops.bk.partial")}</Chip>
      <span>{t("ops.bk.partialWhat", { names: skipped.map((e) => ENGINE[e] ?? e).join(", ") })}</span>
    </span>
  );
}
