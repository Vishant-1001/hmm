import { LIMIT_NAME, type Flat, type FlatResult, type LimitKey, type Rules } from "./types";

const KEYS: LimitKey[] = ["bedrooms", "kitchen", "toilets", "showers"];

function NumberField({ label, unit, value, min, max, step, onChange }: {
  label: string; unit?: string; value: number; min: number; max: number; step: number; onChange: (n: number) => void;
}) {
  return (
    <label className="field">
      <span>{label}{unit && <small> {unit}</small>}</span>
      {/* NaN marks an empty box: the page then asks for a number instead of guessing one. */}
      <input type="number" inputMode="decimal" min={min} max={max} step={step}
        value={Number.isNaN(value) ? "" : value} onChange={(e) => onChange(e.target.valueAsNumber)} />
    </label>
  );
}

export function FlatPanel({ flat, result, rules, onChange }: {
  flat: Flat; result: FlatResult; rules: Rules; onChange: (f: Flat) => void;
}) {
  const top = Math.max(...KEYS.map((k) => result.limits[k]), 1);
  const setRoom = (id: string, patch: { area_m2?: number; people?: number }) =>
    onChange({ ...flat, rooms: flat.rooms.map((r) => (r.id === id ? { ...r, ...patch } : r)) });

  return (
    <aside className="panel" aria-label={`Flat ${flat.id} details`}>
      <h2>Flat {flat.id}</h2>
      <p className="verdict" aria-live="polite">
        <strong>{result.limit}</strong>
        <span>people at most, set by {result.decided_by.map((k) => LIMIT_NAME[k].toLowerCase()).join(" and ")}</span>
      </p>

      <h3>What each rule allows</h3>
      <ul className="limits">
        {KEYS.map((k) => (
          <li key={k} className={result.decided_by.includes(k) ? "decides" : ""}>
            <span className="limit-row"><span>{LIMIT_NAME[k]}</span><b>{result.limits[k]}</b></span>
            <span className="bar"><i style={{ width: `${(result.limits[k] / top) * 100}%` }} /></span>
            <small>{rules.rules[k].text}. <a href={rules.guide} target="_blank" rel="noreferrer">{rules.rules[k].source}</a></small>
          </li>
        ))}
      </ul>

      <h3>Measurements</h3>
      <div className="room-fields">
        {flat.rooms.map((r) => (
          <fieldset key={r.id}>
            <legend>{r.name}</legend>
            <NumberField label="Area" unit="m²" value={r.area_m2} min={0.1} max={500} step={0.1} onChange={(n) => setRoom(r.id, { area_m2: n })} />
            <NumberField label="People today" value={r.people} min={0} max={50} step={1} onChange={(n) => setRoom(r.id, { people: n })} />
          </fieldset>
        ))}
        <fieldset>
          <legend>Shared rooms</legend>
          <NumberField label="Kitchen" unit="m²" value={flat.kitchen_m2} min={0.1} max={500} step={0.1} onChange={(n) => onChange({ ...flat, kitchen_m2: n })} />
          <NumberField label="Full bathrooms" value={flat.full_baths} min={0} max={20} step={1} onChange={(n) => onChange({ ...flat, full_baths: n })} />
          <NumberField label="Separate toilets" value={flat.toilets} min={0} max={20} step={1} onChange={(n) => onChange({ ...flat, toilets: n })} />
          <NumberField label="Separate showers" value={flat.showers} min={0} max={20} step={1} onChange={(n) => onChange({ ...flat, showers: n })} />
        </fieldset>
      </div>
    </aside>
  );
}
