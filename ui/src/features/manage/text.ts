import { t } from "../../i18n";

// Teks yang dikirim server/CLI dalam bahasa Indonesia untuk halaman kelompok Kelola -> bahasa UI.
// Yang tidak dikenal tampil apa adanya: lebih baik teks asli daripada kosong.

const tr = (key: string, fallback: string, vars?: Record<string, string | number>) => {
  const s = t(key, vars);
  return s === key ? fallback : s;
};

/** Petunjuk isian pengaturan PHP/database, dikenali lewat nama kuncinya (cli/labcli/ini.py dan dbcfg.py). */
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

/** Status worker/cron dari `lab worker|job list`. */
export const taskStatus = (s: string) => tr(`manage.task.st.${s.replace(/\s+/g, "-")}`, s);

/** Status container dari Docker (running, exited, ...). */
export const ctrState = (s: string) => tr(`manage.dk.st.${s}`, s);

/** Langkah deploy: label CLI memuat bagian yang berubah (pnpm/npm, versi PHP). Perintah mentah (composer install) tidak diterjemahkan. */
export function stepLabel(s: { id: string; label: string }): string {
  return tr(`manage.dp.${s.id}`, s.label, { pm: s.label.split(" ")[0], v: /FPM (\S+)/.exec(s.label)?.[1] ?? "" });
}

/** Catatan riwayat config situs: "pengaturan", "editor config", "pulihkan versi N", dan bentuk "sebelum: ...". */
export function confNote(note: string): string {
  if (note.startsWith("sebelum: ")) return t("manage.conf.n.before", { what: confNote(note.slice(9)) });
  if (note === "pengaturan") return t("manage.conf.n.settings");
  if (note === "editor config") return t("manage.conf.n.editor");
  const m = /^pulihkan versi (\d+)$/.exec(note);
  return m ? t("manage.conf.n.restore", { id: m[1] }) : note;
}

/** "dari N baris terakhir log" -> kalimat dalam bahasa UI. */
export function trafficNote(note: string): string {
  const m = /(\d+) baris terakhir/.exec(note);
  return m ? t("manage.traffic.lines", { n: m[1] }) : note;
}
