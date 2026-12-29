import { errMsg, matchServerText, summaryLine } from "../../serverText";

export interface FileKeys { file: string; keys: string[] }
/** What a finished clone says about itself. Only names of keys: the CLI never prints a value. */
export interface CloneReport {
  emptied: FileKeys[];
  /** Settings that now keep email on this Mac. */
  muted: FileKeys[];
  /** Schedules (EVENT) in the copied database, switched off. */
  events: string[];
  /** Keys that still work, because it is not known what they are for. */
  unknown: FileKeys[];
  warnings: string[];
  /** One of the warnings is about WordPress; the guide has the steps for it. */
  wordpress: boolean;
  /** Where the database of the copy is. */
  note: string;
}

const names = (s: string) => s.split(", ").filter(Boolean);

/** Reads the summary lines of `macpanel siteclone` (cli/labcli/install.py); the other lines of the output are left out. */
export function cloneReport(output: string): CloneReport {
  const r: CloneReport = { emptied: [], muted: [], events: [], unknown: [], warnings: [], wordpress: false, note: "" };
  for (const line of output.split("\n")) {
    const body = /^(?:OK|PERINGATAN): (.+)$/.exec(line.trim())?.[1];
    const m = body ? matchServerText("jobsum.", body) : null;
    const keys = m && { file: m.args.file, keys: names(m.args.keys ?? "") };
    if (m?.key === "jobsum.clone_emptied") r.emptied.push(keys!);
    else if (m?.key === "jobsum.clone_muted") r.muted.push(keys!);
    else if (m?.key === "jobsum.clone_unknown") r.unknown.push(keys!);
    else if (m?.key === "jobsum.clone_events") r.events.push(...names(m.args.names));
    else if (m?.key === "jobsum.site_cloned") {
      const note = errMsg(m.args.note);
      if (m.args.note.startsWith("PERINGATAN: ")) r.warnings.push(note.replace(/^[A-Z]+: /, ""));
      else r.note = note;
    } else {
      const s = summaryLine(line);
      if (s?.kind === "warn") r.warnings.push(s.text);
      r.wordpress ||= m?.key === "jobsum.clone_wordpress";
    }
  }
  return r;
}
