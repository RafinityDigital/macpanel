import { useState } from "react";
import { Boxes } from "lucide-react";
import { errText, post } from "../../api";
import { Alert, Card, EmptyState, Field, State, Tag, type useLoad } from "../../ui";
import { useT } from "../../i18n";
import { CommandRow } from "../ui/CommandRow";
import { useNoteExpire } from "../ui/useExpire";

export type PhpDefault = {
  default: string;
  installed: string[];
  shims_ready: boolean;
  shell_ready: boolean;
  brew_linked: string;
  sites: { site: string; version: string | null }[];
};

/** Number of sites per PHP version, sorted by version. Stays compact no matter how many sites there are. */
export function webSummary(sites: { site: string; version: string | null }[]): { version: string; n: number }[] {
  const m = new Map<string, number>();
  for (const s of sites) {
    if (s.version) {
      m.set(s.version, (m.get(s.version) ?? 0) + 1);
    }
  }
  return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0], undefined, { numeric: true })).map(([version, n]) => ({ version, n }));
}

/** `q`: /api/php/default, loaded by the Runtimes page because its list of sites per version is also used when removing PHP. */
export function PhpVersions({ q }: { q: ReturnType<typeof useLoad<PhpDefault>> }) {
  const t = useT();
  const { data, error, loading, reload } = q;
  // The user's choice is kept separate from the data: a reload must not put it back to the active version.
  const [own, setOwn] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const pick = data?.installed.includes(own) ? own : data?.default || data?.brew_linked || data?.installed[0] || "";
  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await post("/api/php/default", { version: pick });
      setOwn("");
      setMsg({ tone: "ok", text: t("phpv.saved", { v: pick }) });
      void reload();
    } catch (x) {
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const web = webSummary(data?.sites ?? []);
  const effective = data?.default || data?.brew_linked || "";
  return (
    <Card title={t("phpv.title")}>
      <State loading={loading && !data} error={error} stale={!!data} onRetry={reload}>
        {data && data.installed.length === 0 && <EmptyState compact kind="start" icon={Boxes} title={t("phpv.none.t")} desc={t("phpv.none.d")} />}
        {data && data.installed.length > 0 && (
          <>
            <p className="small muted">{t("phpv.intro")}</p>
            <dl className="kv pub-kv">
              <div>
                <dt>{t("phpv.cli")}</dt>
                <dd className="row">
                  <Tag>PHP {effective || "-"}</Tag>
                  {!data.default && <span className="small muted">{t("phpv.cliBrew")}</span>}
                </dd>
              </div>
              <div>
                <dt>{t("phpv.web")}</dt>
                <dd className="row">
                  {web.length === 0 ? <span className="muted">{t("phpv.webNone")}</span> : web.map((w) => <Tag key={w.version}>{t("phpv.sites", { v: w.version, n: w.n })}</Tag>)}
                  <a className="small phpv-more" href="#/website">{t("phpv.seeSites")}</a>
                </dd>
              </div>
            </dl>
            <Field label={t("phpv.pick")} hint={t("phpv.pickHint")}>
              {(id, dd) => (
                <select id={id} aria-describedby={dd} value={pick} onChange={(e) => setOwn(e.target.value)} disabled={busy}>
                  {data.installed.map((v) => <option key={v} value={v}>PHP {v}</option>)}
                </select>
              )}
            </Field>
            <div className="row">
              <button type="button" className="btn btn-primary" disabled={busy || !pick || pick === data.default} onClick={save}>
                {busy ? t("common.processing") : t("phpv.save")}
              </button>
              {!busy && pick === data.default && <span className="small muted">{t("phpv.same", { v: pick })}</span>}
            </div>
            {!data.shims_ready || !data.shell_ready ? (
              <div className="alert alert-warn" role="status">
                <CommandRow label={t("phpv.noShim")} cmd="macpanel php shims" />
              </div>
            ) : (
              <p className="small muted">{t("phpv.order")}</p>
            )}
          </>
        )}
      </State>
      {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
    </Card>
  );
}
