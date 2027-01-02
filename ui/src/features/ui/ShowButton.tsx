import { useT } from "../../i18n";

/** Show or hide what is typed in a password field. As wide as the longer of its two words: with the longer one it no longer fit beside the field on a phone, and everything below moved. */
export function ShowButton({ show, set, disabled, of }: { show: boolean; set: (show: boolean) => void; disabled?: boolean; /** the field, for screen readers, where there are several */ of?: string }) {
  const t = useT();
  const word = (on: boolean) => t(on ? "settings.users.hide" : "settings.users.show");
  return <button type="button" className="btn btn-two" data-other={word(!show)} disabled={disabled} onClick={() => set(!show)} aria-pressed={show}>{word(show)}{of && <span className="sr"> {of}</span>}</button>;
}
