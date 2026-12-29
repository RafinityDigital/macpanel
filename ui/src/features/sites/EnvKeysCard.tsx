import { Check, Copy, FileQuestion } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { getRole } from "../../role";
import { Alert, Card, EmptyState, State, Tag, useLoad } from "../../ui";
import { useCopy } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";

// Icon: FileQuestion = there is no example file to compare with.

export interface EnvKeys { sample: string; exists: boolean; missing: string[]; empty: string[]; extra: string[]; twice: string[] }

/** Which settings the project expects and .env does not have. The server sends names only. `saved` changes when .env was saved, so that it is read again. */
export default function EnvKeysCard(p: { name: string; saved: number }) {
  return getRole() === "viewer" ? null : <Compared {...p} />; // refused by the server, like .env itself; the card above says so
}

function Compared({ name, saved }: { name: string; saved: number }) {
  const t = useT();
  const q = useLoad(() => get<EnvKeys>(`/api/sites/${name}/env/keys`), [name, saved]);
  const copy = useCopy();
  const d = q.data;
  return (
    <Card title={t("dev.envkeys.title")}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && !d.sample && <EmptyState kind="off" compact icon={FileQuestion} title={t("empty.envkeys.t")} desc={t("empty.envkeys.d")} />}
        {d?.sample && (
          <div className="stack">
            <p className="small muted">{t("dev.envkeys.intro", { file: d.sample })}</p>
            {!d.exists && <Alert tone="warn">{t("dev.envkeys.noEnv", { file: d.sample })}</Alert>}
            {d.missing.length > 0 ? (
              <section className="stack" aria-labelledby="envk-missing">
                <h3 id="envk-missing" className="h3">{t("dev.envkeys.missing")}</h3>
                <Names names={d.missing} />
                <div>
                  <button type="button" className="btn" onClick={() => void copy.copy(d.missing.map((k) => `${k}=`).join("\n"))}>
                    {copy.state === "ok" ? <Check size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />}
                    {t(copy.state === "ok" ? "cmd.copied" : "dev.envkeys.copy")}
                  </button>
                  <p className={copy.state === "fail" ? "small" : "sr"} role="status">{copy.state === "ok" ? t("cmd.copied") : copy.state === "fail" ? t("system.clipFail") : ""}</p>
                </div>
              </section>
            ) : (
              <EmptyState kind="ok" compact title={t("empty.envkeys.ok.t")} />
            )}
            <Group title={t("dev.envkeys.twice")} note={t("dev.envkeys.twiceNote")} names={d.twice} />
            <Group title={t("dev.envkeys.empty")} note={t("dev.envkeys.emptyNote")} names={d.empty} />
            <Group title={t("dev.envkeys.extra")} note={t("dev.envkeys.extraNote", { file: d.sample })} names={d.extra} />
          </div>
        )}
      </State>
    </Card>
  );
}

function Group({ title, note, names }: { title: string; note: string; names: string[] }) {
  const t = useT();
  if (names.length === 0) return null;
  return (
    <Fold title={title} meta={t("dev.envkeys.count", { n: names.length })}>
      <p className="small muted">{note}</p>
      <Names names={names} />
    </Fold>
  );
}

export function Names({ names }: { names: string[] }) {
  return <ul className="env-names mono">{names.map((k) => <li key={k}><Tag>{k}</Tag></li>)}</ul>;
}
