import { LOCALES, currentLang, t } from "../../i18n";

/** Audit action code from the server (login_ok, backup_run, ...) -> a readable sentence. A new code without a translation is shown as plain words (underscores
 *  become spaces), not as the raw code. */
export function auditLabel(action: string): string {
  const key = `audit.act.${action}`;
  if (key in (LOCALES[currentLang()]?.messages ?? {})) return t(key);
  const words = action.replace(/_+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : action;
}
