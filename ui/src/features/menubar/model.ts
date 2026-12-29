import { get, post } from "../../api";
import { trackJob } from "../../jobs";
import { useSharedPoll } from "../../sharedPoll";
import { t } from "../../i18n";
import type { Tone } from "../../ui";

/** internal/menubar/status.go. off = installed, but it has not asked the panel for anything in the last minutes. */
export type Menubar = { state: "none" | "foreign" | "off" | "on"; version: string; here: boolean; offer: boolean };

export const APP = "menubar";
export const useMenubar = () => useSharedPoll<Menubar>("menubar", () => get<Menubar>("/api/menubar"), 60_000);
export const TONE: Record<Menubar["state"], Tone> = { none: "mute", foreign: "warn", off: "warn", on: "ok" };

export async function installMenubar(done: () => void) {
  const r = await post<{ job: number }>(`/api/apps/${APP}/install`, {});
  trackJob(r.job, t("apps.job.install", { name: t("menubar.name") }), done);
}
