import type { ReactNode } from "react";
import { CircleCheck, CirclePlus, PlugZap, SearchX, type LucideIcon } from "lucide-react";
import { useT } from "../../i18n";

// Default icon per kind: check = fine, plus = nothing there yet (better replaced by the feature's icon), crossed magnifier = no results, plug = unavailable.

/**
 * Four kinds of empty state:
 * - ok: all fine (no updates, no alerts). Good news, not emptiness.
 * - start: nothing there yet. Explain what the feature does and point to an action that is ALREADY on the page.
 * - search: the search/filter found nothing. Always with a button that really clears the query/filter.
 * - off: the feature is unavailable (service down, disk disconnected, not set up yet). State the reason and the step to take.
 */
export type EmptyKind = "ok" | "start" | "search" | "off";

export interface EmptyAction {
  label: string;
  onClick?: () => void;
  /** Internal (#/page) or external link; used when there is no onClick. */
  href?: string;
  icon?: LucideIcon;
  disabled?: boolean;
  /** Forces the primary button style (default: primary only for the "start" kind). */
  primary?: boolean;
}

export interface EmptyProps {
  kind: EmptyKind;
  title: string;
  desc?: ReactNode;
  icon?: LucideIcon;
  action?: EmptyAction | null;
  /** Second action (e.g. a link to a guide) next to the main action. */
  secondary?: EmptyAction | null;
  /** Compact version for small cards/subsections: small icon, left-aligned, one line when it fits. */
  compact?: boolean;
}

const ICON: Record<EmptyKind, LucideIcon> = { ok: CircleCheck, start: CirclePlus, search: SearchX, off: PlugZap };

function ActionButton({ a, primary }: { a: EmptyAction; primary: boolean }) {
  const Icon = a.icon;
  const cls = primary ? "btn btn-primary" : "btn";
  const inner = (
    <>
      {Icon && <Icon size={16} aria-hidden="true" />}
      {a.label}
    </>
  );
  if (!a.onClick && a.href) {
    const ext = /^https?:/.test(a.href);
    return (
      <a className={cls} href={a.href} {...(ext ? { target: "_blank", rel: "noopener noreferrer" } : {})}>
        {inner}
      </a>
    );
  }
  return (
    <button type="button" className={cls} onClick={a.onClick} disabled={a.disabled}>
      {inner}
    </button>
  );
}

/** An empty state that explains: icon, short title, one sentence, and an action if there is one. The title is plain text (not a heading) so that the heading
 *  order of the page stays intact. */
export function EmptyState({ kind, title, desc, icon, action, secondary, compact }: EmptyProps) {
  const Icon = icon ?? ICON[kind];
  // The main action of "start" stands out; in the other kinds the action is a recovery (check again, clear search), hence a normal button.
  const primary = kind === "start";
  const live = kind === "ok" || kind === "search";
  return (
    <div className={`es es-${kind}${compact ? " es-compact" : ""}`} data-empty={kind} {...(live ? { role: "status" } : {})}>
      <span className="es-ic" aria-hidden="true">
        <Icon size={compact ? 18 : 24} />
      </span>
      <div className="es-main">
        <p className="es-title">{title}</p>
        {desc && <p className="es-desc">{desc}</p>}
      </div>
      {(action || secondary) && (
        <div className="row es-act">
          {action && <ActionButton a={action} primary={action.primary ?? primary} />}
          {secondary && <ActionButton a={secondary} primary={false} />}
        </div>
      )}
    </div>
  );
}

/** EmptyState props for "no results"; used by EmptySearch and State (emptyState). An empty `q` means that only the filter is active. */
export function searchEmpty(t: (k: string, v?: Record<string, string | number>) => string, q: string, onClear: () => void, what?: string): EmptyProps {
  const query = q.trim();
  return {
    kind: "search",
    title: query ? t("empty.search.title", { q: query }) : t("empty.filter.title"),
    desc: what ?? (query ? t("empty.search.desc") : t("empty.filter.desc")),
    action: { label: query ? t("empty.search.clear") : t("empty.filter.reset"), onClick: onClear },
  };
}

/**
 * No results for the search/filter.
 * onClear MUST really clear the query and the filter (useListView.clear does).
 */
export function EmptySearch({ q, onClear, compact, what }: { q: string; onClear: () => void; compact?: boolean; what?: string }) {
  const t = useT();
  return <EmptyState {...searchEmpty(t, q, onClear, what)} compact={compact} />;
}
