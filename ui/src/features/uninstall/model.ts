import { currentLang, t } from "../../i18n";

// Uninstalling the panel: the panel only shows the commands and runs nothing (it needs sudo and deletes itself).
// The content follows build_plan() and kept() in cli/labcli/uninstall.py; the exact list is always printed by the "Show the plan" step.
export type LevelId = 1 | 2 | 3;
export interface Level {
  id: LevelId;
  title: string;
  hint: string;
  what: string[];
  keeps: string[];
  danger: boolean;
}

const level = (id: LevelId, what: number, keeps: number, danger = false): Level => {
  const list = (k: "w" | "k", n: number) => Array.from({ length: n }, (_, i) => t(`system.un.L${id}.${k}${i + 1}` as "system.un.L1.w1"));
  return {
    id,
    danger,
    get title() { return t(`system.un.L${id}.title`); },
    get hint() { return t(`system.un.L${id}.hint`); },
    get what() { return list("w", what); },
    get keeps() { return list("k", keeps); },
  };
};

export const LEVELS: Level[] = [level(1, 4, 5), level(2, 5, 3), level(3, 4, 4, true)];

/** The plan and its questions are printed in the panel's language; Indonesian is the default of the command. */
export const uninstallLang = () => (currentLang() === "id" ? "" : " --lang en");

/** Commands: first the plan (safe, without --apply), then the run. */
export function planCommand(id: LevelId, backupDir = "~/Backups-macpanel"): string {
  return `macpanel uninstall --level ${id}${id === 3 ? ` --backup-dir ${backupDir}` : ""}${uninstallLang()}`;
}

export function applyCommand(id: LevelId, backupDir = "~/Backups-macpanel"): string {
  return `${planCommand(id, backupDir)} --apply`;
}
