import { useT } from "../../i18n";
import { Chip } from "../../ui";

const ENGINE: Record<string, string> = { pgsql: "PostgreSQL", mysql: "MySQL", mariadb: "MariaDB" };
/** An entry of `skipped`: a database engine, or a Docker app as docker:<project>. */
const skippedName = (e: string) => (e.startsWith("docker:") ? `${e.slice(7)} (Docker)` : (ENGINE[e] ?? e));

/** Backup sebagian: menyebut database yang tidak ikut karena tidak bisa di-dump (biasanya sedang dihentikan). Tidak tampil untuk backup lengkap. */
export function PartialNote({ skipped }: { skipped?: readonly string[] | null }) {
  const t = useT();
  if (!skipped?.length) return null;
  return (
    <span className="loc-cell small">
      <Chip tone="warn">{t("ops.bk.partial")}</Chip>
      <span>{t("ops.bk.partialWhat", { names: skipped.map(skippedName).join(", ") })}</span>
    </span>
  );
}
