import { useT } from "../../i18n";
import { Chip } from "../../ui";
import { Fold } from "../ui/Fold";
import { GROUPS, type Role } from "./model";

/** What somebody with this role may do, where the role is given. Only the risky rights are explained: the others say it in their name. */
export function RightsFold({ role }: { role: Role }) {
  const t = useT();
  const groups = GROUPS.map((g) => ({ ...g, rights: g.rights.filter((r) => role.rights.includes(r.id)) })).filter((g) => g.rights.length > 0);
  const risky = groups.flatMap((g) => g.rights).filter((r) => r.risky).length;
  return (
    <Fold title={t("roles.sum.t")} meta={[t("roles.sum.n", { n: role.rights.length }), ...(risky ? [t("roles.sum.risky", { n: risky })] : [])].join(", ")}>
      {groups.map((g) => (
        <section key={g.id} className="stack-tight">
          <h3 className="h3">{t(g.title)}</h3>
          <ul className="bullets small">
            {g.rights.map((r) => (
              <li key={r.id}>
                {t(`roles.r.${r.id}`)}{r.risky && <> <Chip tone="warn">{t("roles.risky")}</Chip><span className="muted block">{t(`roles.r.${r.id}.d`)}</span></>}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </Fold>
  );
}
