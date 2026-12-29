import type { Facet } from "../list/paging";
import type { Site } from "./types";
import { t } from "../../i18n";

// One choice at a time. "System" and "Paused" cut across the types, so their counts can overlap with the type tabs.
export const SITE_FACETS: Facet<Site>[] = [
  { id: "php", label: "PHP", test: (s) => s.mode === "php" },
  { id: "proxy", label: "Proxy", test: (s) => s.mode === "proxy" },
  { id: "statis", get label() { return t("dev.site.mode.statis"); }, test: (s) => s.mode === "statis" },
  { id: "apache", label: "Apache", test: (s) => s.mode === "apache" },
  { id: "kustom", get label() { return t("dev.site.mode.kustom"); }, test: (s) => s.mode === "kustom" },
  { id: "sistem", get label() { return t("nav.system"); }, test: (s) => s.system },
  { id: "salinan", get label() { return t("prv.facet"); }, test: (s) => !!s.copy },
  { id: "jeda", get label() { return t("dev.site.paused"); }, test: (s) => !s.enabled },
];
