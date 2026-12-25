import { localeTag, t } from "../../i18n";
import { jobReason } from "../../jobs";
import { sentence } from "../../ui";

/** Message for a failed job: the reason in one sentence (the last `lab:` line, or else the last line), then where the full log is.
 *  The log can be hundreds of KB; written out in full, the message that sticks to the screen would cover the whole page. */
export function jobFail(out: string, fallback: string): string {
  const why = sentence(jobReason(out)) || fallback;
  return `${/[.!?…]$/.test(why) ? why : `${why}.`} ${t("manage.job.fullLog")}`;
}

// Texts that the server/CLI sends in Indonesian for the pages of the Manage group -> the UI language.
// Unknown ones show as they are: better the original text than nothing.

const tr = (key: string, fallback: string, vars?: Record<string, string | number>) => {
  const s = t(key, vars);
  return s === key ? fallback : s;
};

/** Hints for the PHP/database settings fields, recognized by the name of their key (cli/labcli/ini.py and dbcfg.py). */
const HINT: Record<string, string> = {
  innodb_buffer_pool_size: "mb",
  max_allowed_packet: "packet",
  long_query_time: "sec60",
  maxmemory: "maxmem",
  appendonly: "yesno",
  save: "save",
  memory_limit: "memlimit",
  upload_max_filesize: "size",
  post_max_size: "size",
  max_execution_time: "exec",
  max_input_time: "sec",
  max_input_vars: "vars",
  "date.timezone": "tz",
  pm: "pm",
  "pm.max_children": "children",
  "pm.start_servers": "start",
  "pm.min_spare_servers": "minspare",
  "pm.max_spare_servers": "maxspare",
  "pm.process_idle_timeout": "idle",
  "pm.max_requests": "requests",
};
export const cfgHint = (key: string, fallback: string) => (Object.hasOwn(HINT, key) ? t(`manage.hint.${HINT[key]}`) : fallback);

/** Worker/cron status from `lab worker|job list`. */
export const taskStatus = (s: string) => tr(`manage.task.st.${s.replace(/\s+/g, "-")}`, s);

/** Container status from Docker (running, exited, ...). */
export const ctrState = (s: string) => tr(`manage.dk.st.${s}`, s);

/** Deploy step: the CLI label contains a part that varies (pnpm/npm, the PHP version). Raw commands (composer install) are not translated. */
export function stepLabel(s: { id: string; label: string }): string {
  return tr(`manage.dp.${s.id}`, s.label, { pm: s.label.split(" ")[0], v: /FPM (\S+)/.exec(s.label)?.[1] ?? "", names: s.label.split(": ").slice(1).join(": ") });
}

/** Note in the history of a site config: "pengaturan", "editor config", "pulihkan versi N", and the form "sebelum: ...". */
export function confNote(note: string): string {
  if (note.startsWith("sebelum: ")) return t("manage.conf.n.before", { what: confNote(note.slice(9)) });
  if (note === "pengaturan") return t("manage.conf.n.settings");
  if (note === "editor config") return t("manage.conf.n.editor");
  const m = /^pulihkan versi (\d+)$/.exec(note);
  return m ? t("manage.conf.n.restore", { id: m[1] }) : note;
}

/** "dari N baris terakhir log" -> a sentence in the UI language. */
export function trafficNote(note: string): string {
  const m = /(\d+) baris terakhir/.exec(note);
  return m ? t("manage.traffic.lines", { n: Number(m[1]).toLocaleString(localeTag()) }) : note;
}

const LOG_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The day in the nginx log is always in English ("24/Dec/2026") -> "24 Des" or "Dec 24", depending on the UI language. */
export function logDay(day: string): string {
  const m = /^(\d{2})\/([A-Z][a-z]{2})\/(\d{4})$/.exec(day);
  const mon = m ? LOG_MONTHS.indexOf(m[2]) : -1;
  return m && mon >= 0 ? new Date(Number(m[3]), mon, Number(m[1])).toLocaleDateString(localeTag(), { day: "numeric", month: "short" }) : day;
}
