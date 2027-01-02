import { hostsErr, ipsErr, normalizeHosts } from "./hosts";
import { useLayoutEffect, useState } from "react";
import { Plus, Route, Trash2 } from "lucide-react";
import { post } from "../../api";
import { isOperator } from "../../role";
import { Alert, Card, Chip, EmptyState, Field, Form, FormEnd, Send, Tag, inRange, unless, useReply } from "../../ui";
import { SAID } from "../../pages/Installer";
import { Rewrite, Model } from "./types";
import { sortVersions, usePhpPreferred, usePhpVersions } from "./usePhpVersions";
import { useT, currentTld } from "../../i18n";
import { useExpire, useNoteExpire } from "../ui/useExpire";

/** Preset names that the user reads; the value stays the id known to the server. */
const PRESET: Record<string, string> = { laravel: "Laravel", wordpress: "WordPress", spa: "SPA" };

export function SettingsForm({ name, kind, initial, system, section, onSaved, onDirty }: { name: string; kind: string; initial: Model; system: boolean; section: string; onSaved: () => void; onDirty?: (d: boolean) => void }) {
  const t = useT();
  const phpVersions = usePhpVersions();
  const preferred = usePhpPreferred();
  const [m, setM] = useState<Model>({ ...initial, rewrites: initial.rewrites ?? [] });
  const [replace, setReplace] = useState(false);
  const [busy, setBusy] = useState(false);
  const [aliasText, setAliasText] = useState((initial.aliases ?? []).join("\n"));
  // The raw text, not the filtered result: the empty line that Enter just made must stay so that a second IP can be typed.
  const [ipText, setIpText] = useState((initial.allow_ips ?? []).join("\n"));
  const [msg, setMsg] = useState<{ tone: "ok"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const said = useReply<"target" | "aliases" | "ips">({
    ...(section === "umum" && { target: [...SAID.folder, ...SAID.port] }),
    ...(section === "domain" && { aliases: ["err.sites.domain_already_used_another", "err.sites.additional_domains_look_like", "err.sites.additional_domain_listed_twice", "err.sites.additional_domain_look_like", "err.sites.most_10_additional_domains", "err.sites.operator_domain"] }),
    ...(section === "akses" && { ips: ["err.sites.ip_inside_tailnetloopback_network", "err.sites.most_20_ip_rules"] }),
  });
  useExpire(said.rest, said.clear);
  const [saved, setSaved] = useState(m);
  const dirty = JSON.stringify(m) !== JSON.stringify(saved);
  // A layout effect: once the page says "Saved", another tab must open without a question. A normal effect runs a moment later.
  useLayoutEffect(() => {
    onDirty?.(dirty);
    return () => onDirty?.(false);
  }, [dirty, onDirty]);
  // The site's version is always among the options, even when removed from the server: without this <select> shows another version that was never chosen.
  const phpOptions = sortVersions([...phpVersions, m.php ?? ""].filter(Boolean));
  const set = <K extends keyof Model>(k: K, v: Model[K]) => setM((p) => ({ ...p, [k]: v }));
  const fixed = isOperator(); // the server refuses another kind, folder or port (internal/sites/operatorconf.go)
  const presets = m.mode === "php" ? ["laravel", "wordpress"] : m.mode === "statis" ? ["static", "spa"] : [];
  const kindLabel: Record<string, string> = { legacy: t("dev.set.kind.legacy"), custom: t("dev.set.kind.custom") };

  const outside = !hostsErr(normalizeHosts(aliasText)) && (m.aliases ?? []).some((x) => !x.endsWith(`.${currentTld()}`));
  // rewriteOK and the start of the target in internal/sites. A rule is a row of a table, so what is wrong is said next to the button.
  const chars = /^[A-Za-z0-9_\-./^$()*+?|[\]:%=&~,@!]+$/;
  const ruleOk = (r: Rewrite) => ({ from: chars.test(r.from), to: chars.test(r.to) && /^(\/|https?:\/\/)/.test(r.to) });
  const bare = m.rewrites.findIndex((r) => !r.from || !r.to) + 1;
  const odd = m.rewrites.findIndex((r) => !(ruleOk(r).from && ruleOk(r).to)) + 1;

  const save = async () => {
    setBusy(true);
    setMsg(null);
    said.clear();
    try {
      const body: Record<string, unknown> = { ...m, aliases: normalizeHosts((m.aliases ?? []).join("\n")), max_body_mb: Number(m.max_body_mb), read_timeout_s: Number(m.read_timeout_s) };
      if (replace) body.replace = true;
      await post(`/api/sites/${name}/settings`, body);
      setSaved(m);
      setMsg({ tone: "ok", text: t("dev.set.saved") });
      setTimeout(onSaved, 700);
    } catch (x) {
      said.fail(x);
    } finally {
      setBusy(false);
    }
  };
  const addRule = () => set("rewrites", [...m.rewrites, { from: "", to: "", flag: "" }]);
  const editRule = (i: number, k: keyof Rewrite, v: string) => set("rewrites", m.rewrites.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const dropRule = (i: number) => set("rewrites", m.rewrites.filter((_, j) => j !== i));

  return (
    <Form onSubmit={save} className="stack-l">
      {/* A config made by the panel is the normal case; this line only helps when there is something to know before saving. */}
      {kindLabel[kind] && (
        <p className="small muted">
          {t("dev.set.status")}: {kind === "custom" ? <Chip tone="warn">{kindLabel[kind]}</Chip> : <Tag>{kindLabel[kind]}</Tag>}
          {kind === "legacy" && ` ${t("dev.set.legacyNote")}`}
        </p>
      )}
      {kind === "custom" && !system && (
        <label className="check">
          <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
          {t("dev.set.override")}
        </label>
      )}
      <fieldset className="fs" disabled={system || busy}>
        {section === "domain" ? (
          <Card title={t("dev.set.domains")}>
            <p className="small muted">
              {t("dev.set.dom1")} <span className="mono">{`www.${currentTld()}`}</span>. {t("dev.set.dom2")} <span className="mono">{t("dev.set.domForm")}</span> {t("dev.set.dom3")}
            </p>
            <Field label={t("dev.set.domains")} hint={t("dev.set.mainName", { name })} err={hostsErr(normalizeHosts(aliasText))} late reply={said.at("aliases")}>
              {(id, dd, bad) => (
                <textarea id={id} aria-describedby={dd} aria-invalid={bad} className="mono" rows={4} placeholder={t("dev.set.domPh")} value={aliasText} onChange={(e) => { setAliasText(e.target.value); set("aliases", e.target.value.split("\n").map((x) => x.trim().toLowerCase()).filter(Boolean)); }} onBlur={(e) => { const h = normalizeHosts(e.target.value); setAliasText(h.join("\n")); set("aliases", h); }} spellCheck={false} />
              )}
            </Field>
            <p className="small muted">{t("dev.set.domPublicNote")}</p>
            <p className="small muted">{t("dev.set.domTunnelNote")}</p>
            {outside && (
              <>
                <div className="alert alert-warn" role="alert">{t("dev.set.domPublicWarn")}</div>
                <label className="check">
                  <input type="checkbox" checked={!!m.public_ack} onChange={(e) => set("public_ack", e.target.checked)} />
                  {t("dev.set.domPublicAck")}
                </label>
              </>
            )}
          </Card>
        ) : section === "akses" ? (
          <Card title={t("dev.set.access")}>
            <p className="small muted">{t("dev.set.accessNote")}</p>
            <Field label={t("dev.set.allowIps")} hint={t("dev.set.allowIpsHint")} err={ipsErr(m.allow_ips ?? [])} late reply={said.at("ips")}>
              {(id, dd, bad) => (
                <textarea id={id} aria-describedby={dd} aria-invalid={bad} className="mono" rows={3} placeholder="100.64.0.10" value={ipText} onChange={(e) => { setIpText(e.target.value); set("allow_ips", e.target.value.split("\n").map((x) => x.trim()).filter(Boolean)); }} spellCheck={false} />
              )}
            </Field>
            <div className="checks">
              <label className="check">
                <input type="checkbox" checked={!!m.auth} onChange={(e) => set("auth", e.target.checked)} />
                {t("dev.set.basicAuth")}
              </label>
            </div>
          </Card>
        ) : section === "umum" ? (
          <Card title={t("dev.set.general")}>
            {fixed && <p className="small muted">{t("dev.set.operatorLocked")}</p>}
            <div className="grid2">
              <Field label={t("dev.site.kind")}>
                {(id) => (
                  <select id={id} disabled={fixed} value={m.mode} onChange={(e) => setM({ ...m, mode: e.target.value, preset: e.target.value === "php" ? "laravel" : e.target.value === "statis" ? "static" : "", php: e.target.value === "php" ? m.php || preferred : "" })}>
                    <option value="php">PHP</option>
                    <option value="statis">{t("dev.site.mode.statis")}</option>
                    <option value="proxy">Proxy</option>
                  </select>
                )}
              </Field>
              <Field label={m.mode === "proxy" ? t("dev.site.appPort") : t("dev.site.folder")} hint={m.mode === "proxy" ? t("dev.site.portHint") : t("dev.site.pathHint")} need={!m.target} err={m.target === saved.target && m.mode === saved.mode ? "" : m.mode === "proxy" ? inRange(m.target, 1024, 65535) : unless(m.target, /^~?\//, t("dev.site.pathBad"))} late={m.mode === "proxy" ? /^\d{1,3}$/.test(m.target) : m.target === "~"} reply={said.at("target")}>
                {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} className="mono" placeholder={m.mode === "proxy" ? "3000" : t("dev.site.folderPh")} value={m.target} disabled={fixed} onChange={(e) => set("target", e.target.value)} required />}
              </Field>
              {m.mode === "php" && (
                <Field label={t("dev.site.phpVer")} hint={t("dev.set.phpHint")}>
                  {(id, d) => (
                    <select id={id} aria-describedby={d} value={m.php} onChange={(e) => set("php", e.target.value)}>
                      {phpOptions.map((v) => <option key={v} value={v}>{v}{phpVersions.length > 0 && !phpVersions.includes(v) ? ` (${t("svc.state.not_installed")})` : ""}</option>)}
                    </select>
                  )}
                </Field>
              )}
              {presets.length > 0 && (
                <Field label={t("dev.set.preset")} hint={m.mode === "php" ? t("dev.set.presetPhp") : t("dev.set.presetStatic")}>
                  {(id, d) => (
                    <select id={id} aria-describedby={d} value={m.preset} onChange={(e) => set("preset", e.target.value)}>
                      {presets.map((p) => <option key={p} value={p}>{PRESET[p] ?? t("dev.site.mode.statis")}</option>)}
                    </select>
                  )}
                </Field>
              )}
              <Field label={t("dev.set.upload")} err={inRange(String(m.max_body_mb), 1, 1024)}>{(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} type="number" min={1} max={1024} placeholder="50" value={m.max_body_mb} onChange={(e) => set("max_body_mb", Number(e.target.value))} required />}</Field>
              <Field label={t("dev.set.timeout")} err={inRange(String(m.read_timeout_s), 10, 600)} late>{(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} type="number" min={10} max={600} placeholder="60" value={m.read_timeout_s} onChange={(e) => set("read_timeout_s", Number(e.target.value))} required />}</Field>
            </div>
            <div className="checks">
              <label className="check"><input type="checkbox" checked={m.force_https} onChange={(e) => set("force_https", e.target.checked)} />{t("dev.set.forceHttps")}</label>
              <label className="check"><input type="checkbox" checked={m.gzip} onChange={(e) => set("gzip", e.target.checked)} />{t("dev.set.gzip")}</label>
            </div>
          </Card>
        ) : (
          <Card
            title={t("dev.set.rewrite")}
            action={
              <button type="button" className="btn" onClick={addRule} disabled={m.rewrites.length >= 50}>
                <Plus size={18} aria-hidden="true" />
                {t("dev.set.addRule")}
              </button>
            }
          >
            <p className="small muted">{t("dev.set.rw1")} <span className="mono">^/old/(.*)$</span> {t("dev.set.rw2")} <span className="mono">/new/$1</span> {t("dev.set.rw3")}</p>
            {m.rewrites.length === 0 ? (
              <EmptyState kind="start" compact icon={Route} title={t("dev.set.noRules")} desc={t("empty.rw.d")} action={{ label: t("dev.set.addRule"), icon: Plus, onClick: addRule }} />
            ) : (
              <div className="tbl-wrap">
                <table className="tbl tbl-stack">
                  <thead>
                    <tr>
                      <th scope="col">{t("dev.set.fromRegex")}</th>
                      <th scope="col">{t("dev.set.to")}</th>
                      <th scope="col">{t("dev.set.flag")}</th>
                      <th scope="col"><span className="sr">{t("apps.remove")}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {m.rewrites.map((r, i) => (
                      <tr key={i}>
                        <td data-label={t("dev.set.fromRegex")}><input aria-label={t("dev.set.ruleFrom", { n: i + 1 })} aria-invalid={r.from !== "" && !ruleOk(r).from} className="mono" placeholder="^/old/(.*)$" maxLength={200} value={r.from} onChange={(e) => editRule(i, "from", e.target.value)} required /></td>
                        <td data-label={t("dev.set.to")}><input aria-label={t("dev.set.ruleTo", { n: i + 1 })} aria-invalid={r.to !== "" && !ruleOk(r).to} className="mono" placeholder="/new/$1" maxLength={200} value={r.to} onChange={(e) => editRule(i, "to", e.target.value)} required /></td>
                        <td data-label={t("dev.set.flag")}>
                          <select aria-label={t("dev.set.ruleFlag", { n: i + 1 })} value={r.flag} onChange={(e) => editRule(i, "flag", e.target.value)}>
                            <option value="">{t("dev.set.noFlag")}</option>
                            {["last", "break", "redirect", "permanent"].map((f) => <option key={f}>{f}</option>)}
                          </select>
                        </td>
                        <td className="cell-end">
                          <button type="button" className="btn btn-ghost btn-icon" onClick={() => dropRule(i)} aria-label={t("dev.set.rmRule", { n: i + 1 })}>
                            <Trash2 size={18} aria-hidden="true" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}
      </fieldset>
      {msg && <Alert tone="ok">{msg.text}</Alert>}
      {said.rest && <Alert>{said.rest}</Alert>}
      {!system && (
        <FormEnd
          lacks={[kind === "custom" && !replace && t("dev.set.lack.replace"), section === "domain" && outside && !m.public_ack && t("form.ack"), bare ? t("dev.set.lack.rule", { n: bare }) : odd > 0 && t("dev.set.ruleBad", { n: odd })]}
          ready={t(dirty ? "form.unsaved" : "form.clean")}
        >
          <Send busy={busy}>{busy ? t("dev.php.saving") : t("dev.conf.saveApply")}</Send>
        </FormEnd>
      )}
    </Form>
  );
}
