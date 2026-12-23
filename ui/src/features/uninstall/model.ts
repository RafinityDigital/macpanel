import { currentLang, t } from "../../i18n";

// Mencopot panel: panel hanya menampilkan perintah; tidak menjalankan apa pun (butuh sudo dan menghapus dirinya sendiri).
// Isinya mengikuti build_plan() dan kept() di cli/labcli/uninstall.py; daftar pastinya selalu dicetak langkah "Lihat rencana".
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

export const LEVELS: Level[] = [level(1, 4, 4), level(2, 4, 3), level(3, 4, 3, true)];

/** Rencana dan pertanyaannya dicetak dalam bahasa panel; bahasa Indonesia adalah bawaan perintahnya. */
export const uninstallLang = () => (currentLang() === "id" ? "" : " --lang en");

/** Perintah: rencana dulu (aman, tanpa --apply), lalu menjalankan. */
export function planCommand(id: LevelId, backupDir = "~/Backups-macpanel"): string {
  return `lab uninstall --level ${id}${id === 3 ? ` --backup-dir ${backupDir}` : ""}${uninstallLang()}`;
}

export function applyCommand(id: LevelId, backupDir = "~/Backups-macpanel"): string {
  return `${planCommand(id, backupDir)} --apply`;
}
