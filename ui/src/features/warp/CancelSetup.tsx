import { post } from "../../api";
import { useT } from "../../i18n";
import { ConfirmDialog } from "../../ui";
import { UndoCommand } from "./CopyBlock";

/** Membatalkan penyiapan VPS yang belum selesai. Perintah pembatalan ditampilkan sekarang karena sesudah ini panel tidak lagi mengenal penyiapannya. */
export default function CancelSetup({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const t = useT();
  return (
    <ConfirmDialog
      title={t("vps.discard.title", { id })}
      body={
        <div className="stack">
          <p>{t("vps.discard.body")}</p>
          <UndoCommand id={id} />
        </div>
      }
      word={id}
      verb={t("vps.discard")}
      onClose={onClose}
      onConfirm={async () => {
        await post(`/api/egress-vps/${id}/cancel`, {});
        onDone();
      }}
    />
  );
}
