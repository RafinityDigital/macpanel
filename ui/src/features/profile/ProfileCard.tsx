import { useRef, useState } from "react";
import { Check, ImageUp } from "lucide-react";
import { errText, post } from "../../api";
import { Alert, Card, Field, Form, FormEnd, Send, useReply } from "../../ui";
import { useNoteExpire } from "../ui/useExpire";
import { fileToLogo } from "../appearance/logo";
import LanguageSelect from "./LanguageSelect";
import { useT } from "../../i18n";
import { Avatar, AVATARS, FULL_BAD, setMe, useMe } from "./avatar";

// Icons: ImageUp = upload a photo, Check = the active choice.
export default function ProfileCard() {
  const me = useMe();
  const t = useT();
  // null = not touched yet. The profile can arrive after this card shows (right after signing in); an empty initial copy would look like a change and delete
  // the name on saving.
  const [nameEdit, setName] = useState<string | null>(null);
  const [avatarEdit, setAvatar] = useState<string | null>(null);
  const name = nameEdit ?? me.display_name;
  const avatar = avatarEdit ?? me.avatar;
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const file = useRef<HTMLInputElement>(null);
  const dirty = name.trim() !== me.display_name || avatar !== me.avatar;
  const said = useReply<"name">({ name: ["err.auth.display_name_limited_40", "err.auth.display_name_not_contain"] });
  const save = async () => {
    setBusy(true);
    setMsg(null);
    said.clear();
    try {
      const r = await post<{ display_name: string; avatar: string }>("/api/me/profile", { display_name: name.trim(), avatar });
      setMe(r);
      setName(null);
      setAvatar(null);
      setMsg({ tone: "ok", text: t("settings.pc.saved") });
    } catch (x) {
      if (!said.fail(x)) setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={t("profile.menu")}>
      <Form className="stack" onSubmit={save} autoComplete="off">
        <div className="profile-head">
          <Avatar name={me.user} display={name} avatar={avatar} size={72} />
          <div>
            <p className="profile-name">{name.trim() || me.user}</p>
            <p className="small muted mono">@{me.user}</p>
          </div>
        </div>
        <div className="grid2">
          <Field label={t("settings.pc.display")} hint={t("settings.pc.displayHint")} err={FULL_BAD.test(name) ? t("settings.users.fullBad") : ""} reply={said.at("name")}>
            {(id, d, bad) => <input data-own id={id} aria-describedby={d} aria-invalid={bad} placeholder={me.user} maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <div className="field">
            <LanguageSelect />
            <p className="small muted">{t("lang.hint")}</p>
          </div>
        </div>
        <div className="stack">
          <span className="field-label" id="av-label">Avatar</span>
          <div className="logo-row" role="group" aria-labelledby="av-label">
            <button data-own type="button" className={`logo-opt ${avatar === "" ? "on" : ""}`} aria-pressed={avatar === ""} aria-label={t("settings.pc.initial")} title={t("settings.pc.initial")} onClick={() => setAvatar("")}>
              <Avatar name={me.user} display={name} size={28} />
            </button>
            {AVATARS.map(({ id, Icon }) => (
              <button data-own key={id} type="button" className={`logo-opt ${avatar === `icon:${id}` ? "on" : ""}`} aria-pressed={avatar === `icon:${id}`} aria-label={t(`manage.av.${id}`)} title={t(`manage.av.${id}`)} onClick={() => setAvatar(`icon:${id}`)}>
                <Icon size={20} aria-hidden="true" />
              </button>
            ))}
            <button data-own type="button" className={`logo-opt ${avatar.startsWith("data:") ? "on" : ""}`} aria-pressed={avatar.startsWith("data:")} aria-label={t("settings.pc.upload")} title={t("settings.pc.upload")} onClick={() => file.current?.click()}>
              {avatar.startsWith("data:") ? <Check size={20} aria-hidden="true" /> : <ImageUp size={20} aria-hidden="true" />}
            </button>
            <input data-own ref={file} type="file" accept="image/png,image/jpeg,image/webp" className="sr" tabIndex={-1} aria-hidden="true" onChange={async (e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              try {
                setMsg(null);
                const l = await fileToLogo(f, 96);
                if (l.kind === "img") setAvatar(l.src);
              } catch (x) {
                setMsg({ tone: "bad", text: x instanceof Error ? x.message : t("settings.look.imgFail") });
              }
            }} />
          </div>
          <p className="small muted">{t("settings.pc.photoNote")}</p>
        </div>
        {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
        <FormEnd why={!dirty && t("form.clean")} ready={t("form.unsaved")}>
          <Send data-own busy={busy}>{busy ? t("settings.saving") : t("settings.pc.save")}</Send>
        </FormEnd>
      </Form>
    </Card>
  );
}
