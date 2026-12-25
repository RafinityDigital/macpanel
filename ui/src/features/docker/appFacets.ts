import type { Facet } from "../list/paging";
import { t } from "../../i18n";
import { isInstalled, type AppInfo, type Category } from "./appModel";

const cat = (id: Category): Facet<AppInfo> => ({ id, get label() { return t(`dev.docker.app.cat.${id}`); }, test: (a) => a.category === id });

// One choice at a time. "Installed" cuts across the categories, so the numbers can overlap. FacetBar hides empty categories.
export const APP_FACETS: Facet<AppInfo>[] = [
  { id: "installed", get label() { return t("dev.docker.app.fInstalled"); }, test: isInstalled },
  cat("monitoring"),
  cat("database"),
  cat("developer"),
  cat("productivity"),
  cat("network"),
  cat("storage"),
  cat("media"),
  cat("other"),
];
