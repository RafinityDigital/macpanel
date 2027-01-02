import { useLayoutEffect, useState } from "react";
import { errText, get, post } from "../../api";
import { can } from "../../role";
import { Alert, Card, Field, FieldGroup, FormEnd, OUTSIDE_ROOT, OutsideNotice, Send } from "../../ui";
import { useT } from "../../i18n";
import { useNoteExpire } from "../ui/useExpire";
import EnvKeysCard from "./EnvKeysCard";

const MAX = 65536;

export function EnvEditor({ name, onDirty }: { name: string; onDirty?: (d: boolean) => void }) {
  const t = useT();
  const [state, setState] = useState<"closed" | "loading" | "open">("closed");
  const [content, setContent] = useState("");
  const [saved, setSaved] = useState("");
  const [path, setPath] = useState("");
  const [exists, setExists] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saves, setSaves] = useState(0);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const [outside, setOutside] = useState(false);
  const dirty = state === "open" && content !== saved;
  const tooBig = new TextEncoder().encode(content).length > MAX;
  // A layout effect: once the page says "Saved", another tab must open without a question. A normal effect runs a moment later.
  useLayoutEffect(() => {
    onDirty?.(dirty);
    return () => onDirty?.(false);
  }, [dirty, onDirty]);
  const open = async () => {
    setState("loading");
    setMsg(null);
    try {
      const r = await get<{ content: string; exists: boolean; path: string }>(`/api/sites/${name}/env`);
      setContent(r.content);
      setSaved(r.content);
      setExists(r.exists);
      setPath(r.path);
      setState("open");
    } catch (x) {
      const e = errText(x);
      if (OUTSIDE_ROOT.test(e)) {
        setOutside(true);
      } else {
        setMsg({ tone: "bad", text: e });
      }
      setState("closed");
    }
  };
  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await post(`/api/sites/${name}/env`, { content });
      setExists(true);
      setSaved(content);
      setSaves((n) => n + 1);
      setMsg({ tone: "ok", text: t(can("deploy") ? "dev.env.saved" : "dev.env.savedAsk") });
    } catch (x) {
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Card title={t("dev.env.title")}>
        <p className="small muted">{t("dev.env.note")}</p>
        {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
        {outside ? (
          <OutsideNotice />
        ) : state !== "open" ? (
          <div>
            <button className="btn" onClick={open} disabled={state === "loading"}>{state === "loading" ? t("dev.env.opening") : t("dev.env.open")}</button>
          </div>
        ) : (
          <FieldGroup>
          <div className="stack">
            <p className="small mono">{path}{exists ? "" : t("dev.env.willCreate")}</p>
            <Field titled label={t("dev.env.content")} err={tooBig ? t("dev.env.tooBig") : ""}>
              {(id, dd, bad) => <textarea id={id} aria-describedby={dd} aria-invalid={bad} className="mono env-text" rows={16} placeholder={"APP_ENV=production\nAPP_DEBUG=false"} value={content} onChange={(e) => setContent(e.target.value)} spellCheck={false} autoComplete="off" />}
            </Field>
            <FormEnd why={!dirty && t("form.clean")} ready={t("form.unsaved")}>
              <button className="btn" onClick={() => { setState("closed"); setContent(""); setSaved(""); }}>{dirty ? t("dev.sd.discard") : t("common.close")}</button>
              <Send type="button" busy={busy} onClick={save}>{busy ? t("dev.php.saving") : t("common.save")}</Send>
            </FormEnd>
          </div>
          </FieldGroup>
        )}
      </Card>
      {!outside && <EnvKeysCard name={name} saved={saves} />}
    </>
  );
}
