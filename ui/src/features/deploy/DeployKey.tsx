import { useState } from "react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, FormEnd, Send, State, useLoad } from "../../ui";
import { GitAccess, PublicKey } from "../sites/GitAccess";
import type { KeyInfo } from "../sites/source";
import { Fold } from "../ui/Fold";
import { useNoteExpire } from "../ui/useExpire";

export interface GitInfo { branch: string; commit: string; dirty: boolean; remote: boolean; host: string; path: string; ssh: boolean; deploy_key: boolean; key_lost?: boolean }

/** Which key git pull uses for this site. Shown only for repositories reached over SSH; https needs no key. */
export function DeployKey({ name, git, onChanged }: { name: string; git: GitInfo; onChanged: () => void }) {
  const t = useT();
  const [moving, setMoving] = useState(false);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const use = async (key: "deploy" | "account") => {
    setBusy(true);
    setNote(null);
    try {
      await post(`/api/sites/${name}/deploy/key`, { use: key });
      setNote({ tone: "ok", text: t(key === "deploy" ? "src.use.savedDeploy" : "src.use.savedAccount") });
      setMoving(false);
      onChanged();
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const asking = git.key_lost || (moving && !git.deploy_key); // key_lost: after a reinstall, the key is not in the backup
  const way = git.deploy_key ? (
      <button type="button" className="btn" disabled={busy} onClick={() => void use("account")}>{t(busy ? "common.processing" : "src.use.toAccount")}</button>
    ) : moving ? (
      <button type="button" className="btn" onClick={() => setMoving(false)}>{t("common.cancel")}</button>
    ) : (
      <button type="button" className="btn" onClick={() => setMoving(true)}>{t("src.use.toDeploy")}</button>
    );
  return (
    <Card title={t("src.key.title")}>
      <p className="small">{t(git.key_lost ? "src.use.lost" : git.deploy_key ? "src.use.deploy" : "src.use.account")}</p>
      {git.deploy_key && !git.key_lost && <CurrentKey name={name} git={git} />}
      {asking && <GitAccess host={git.host} path={git.path} site={name} onReady={setReady} />}
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      {asking ? (
        <FormEnd why={!ready && t("form.above")} ready={t("src.lv.can")}>
          {way}
          <Send type="button" busy={busy} onClick={() => void use("deploy")}>{t(busy ? "common.processing" : "src.use.now")}</Send>
        </FormEnd>
      ) : <div className="row-end">{way}</div>}
    </Card>
  );
}

function CurrentKey({ name, git }: { name: string; git: GitInfo }) {
  const t = useT();
  const q = useLoad(() => get<KeyInfo>(`/api/deploy/key?site=${encodeURIComponent(name)}`), [name]);
  return (
    <Fold title={t("src.key.pub")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && <PublicKey value={q.data.key} host={git.host} path={git.path} />}
        {q.data?.own && <p className="small muted">{t("src.key.own")}</p>}
      </State>
    </Fold>
  );
}
