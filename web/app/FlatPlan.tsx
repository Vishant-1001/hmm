import { LIMIT_NAME, type Flat, type FlatResult } from "./types";

function Dots({ filled, open = 0, over = false }: { filled: number; open?: number; over?: boolean }) {
  return (
    <span className="dots" aria-hidden>
      {Array.from({ length: (filled || 0) + open }, (_, i) => (
        <i key={i} className={i >= filled ? "dot open" : over ? "dot over" : "dot"} />
      ))}
    </span>
  );
}

/** One flat on the map. `result` is null when showing where people sleep today. */
export function FlatPlan({ flat, result, selected, onSelect }: {
  flat: Flat; result: FlatResult | null; selected: boolean; onSelect: () => void;
}) {
  const people = flat.rooms.reduce((n, r) => n + (r.people || 0), 0);
  let waiting = people; // people still to be drawn in a legal bed
  const why = result?.decided_by.map((k) => LIMIT_NAME[k].toLowerCase()).join(" and ");
  const baths = flat.full_baths + (result?.added_baths ?? 0);
  const summary = result
    ? `Flat ${flat.id}: limit ${result.limit}, set by ${why}. ${people} people live here.`
    : `Flat ${flat.id}: ${people} people live here.`;

  return (
    <button className={selected ? "flat selected" : "flat"} aria-pressed={selected} aria-label={summary} onClick={onSelect}>
      <span className="flat-head">
        <b>{flat.id}</b>
        <span>{result ? <>Limit <b>{result.limit}</b>, set by {why}</> : `${people} people`}</span>
      </span>
      <span className="rooms">
        {flat.rooms.map((r, i) => {
          const beds = result?.rooms[i].beds ?? 0;
          const filled = result ? Math.min(beds, waiting) : r.people;
          if (result) waiting -= filled;
          const changed = r.kind === "living" && result?.uses_living;
          const idle = result !== null && r.kind === "living" && !result.uses_living;
          return (
            <span key={r.id} className={`room${changed ? " changed" : ""}${idle ? " idle" : ""}`} style={{ flexGrow: r.area_m2 || 1 }}>
              <span className="room-name">{changed ? "New bedroom" : r.name}</span>
              <Dots filled={filled} open={result ? beds - filled : 0} />
              <span className="area">{r.area_m2 || "?"} m²</span>
            </span>
          );
        })}
      </span>
      <span className="services">
        <span style={{ flexGrow: flat.kitchen_m2 || 1 }}>Kitchen {flat.kitchen_m2 || "?"} m²</span>
        {Array.from({ length: baths }, (_, i) => (
          <span key={i} style={{ flexGrow: 4 }} className={i >= flat.full_baths ? "changed" : ""}>
            {i >= flat.full_baths ? "New bath" : "Bath"}
          </span>
        ))}
        {flat.toilets > 0 && <span style={{ flexGrow: 3 }}>WC ×{flat.toilets}</span>}
        {flat.showers > 0 && <span style={{ flexGrow: 3 }}>Shower ×{flat.showers}</span>}
      </span>
      {result && (
        <span className="tray">
          {result.over > 0 ? <><Dots filled={result.over} over /><span>{result.over} over the limit</span></> : <span className="fits">Within the limit</span>}
        </span>
      )}
    </button>
  );
}
