import { useId, useState } from "react";
import { Search } from "lucide-react";
import { useT } from "../../i18n";
import { EmptySearch, Tag } from "../../ui";
import { filterItems } from "../list/paging";

// Icon: Search, as in every other search field.

export interface PickItem { id: string; name: string; /** shown behind the name, and found by the search as well */ tag?: string }

/** Up to this many are seen at a glance; a longer list gets a search field and buttons for all of them at once. */
const FEW = 6;

/** A list of checkboxes that stays usable with many items. What the search hides stays chosen, and the buttons only touch what is shown. */
export function PickList({ label, none, items, value, onChange }: { label: string; none: string; items: PickItem[]; value: string[]; onChange: (ids: string[]) => void }) {
  const t = useT();
  const id = useId();
  const [q, setQ] = useState("");
  const shown = filterItems(items, q, (x) => `${x.name} ${x.tag ?? ""}`);
  const ids = shown.map((x) => x.id);
  const rest = value.filter((x) => !ids.includes(x)); // chosen, but not shown now
  const flip = (x: string) => onChange(value.includes(x) ? value.filter((y) => y !== x) : [...value, x]);
  return (
    <fieldset className="fieldset pick">
      <legend>{label}</legend>
      {items.length > FEW && (
        <div className="search-wrap">
          <Search size={18} className="icon" aria-hidden="true" />
          <input
            type="search"
            aria-label={`${t("list.search")}: ${label}`}
            aria-controls={id}
            placeholder={t("list.hint")}
            maxLength={80}
            autoComplete="off"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.preventDefault(); // it would send the form around it
              if (e.key !== "Escape" || !q) return;
              e.nativeEvent.stopPropagation(); // the first Esc clears the search, only the next one closes the dialog
              setQ("");
            }}
          />
        </div>
      )}
      {items.length > 0 && (
        <div className="row pick-bar">
          <p className="small muted" role="status">{t("roles.pick.n", { n: value.length, all: items.length })}{rest.length > 0 && `. ${t("roles.pick.hidden", { n: rest.length })}`}</p>
          {items.length > FEW && shown.length > 0 && (
            <span className="row">
              <button type="button" className="btn btn-sm" onClick={() => onChange([...rest, ...ids])}>{t(q.trim() ? "roles.pick.these" : "roles.pick.all")}<span className="sr"> {label}</span></button>
              <button type="button" className="btn btn-sm" onClick={() => onChange(rest)}>{t(q.trim() ? "roles.pick.dropThese" : "roles.pick.drop")}<span className="sr"> {label}</span></button>
            </span>
          )}
        </div>
      )}
      {items.length === 0 ? <p className="small muted">{none}</p> : shown.length === 0 ? <EmptySearch q={q} onClear={() => setQ("")} compact /> : (
        <div id={id} className="access-list">
          {shown.map((x) => (
            <label key={x.id} className="check">
              <input type="checkbox" checked={value.includes(x.id)} onChange={() => flip(x.id)} />
              <span className="row"><span className="mono wrap-any">{x.name}</span>{x.tag && <Tag>{x.tag}</Tag>}</span>
            </label>
          ))}
        </div>
      )}
    </fieldset>
  );
}
