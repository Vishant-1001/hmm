"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { getJson, plural, post } from "./api";
import { FlatPanel } from "./FlatPanel";
import { FlatPlan } from "./FlatPlan";
import type { Building, Flat, Option, Rules } from "./types";

const okArea = (n: number) => n > 0 && n <= 500;
const okCount = (n: number, max: number) => Number.isInteger(n) && n >= 0 && n <= max;
const valid = (b: Building) => b.flats.every((f) =>
  okArea(f.kitchen_m2) && [f.full_baths, f.toilets, f.showers].every((n) => okCount(n, 20)) &&
  f.rooms.every((r) => okArea(r.area_m2) && okCount(r.people, 50)));

function works(o: Option) {
  const parts = [];
  if (o.living_changes) parts.push(`${plural(o.living_changes, "living room")} converted`);
  if (o.bath_changes) parts.push(`${plural(o.bath_changes, "bathroom")} added`);
  return parts.join(", ") || "No building works";
}

export default function Page() {
  const demo = useRef<Building | null>(null);
  const [building, setBuilding] = useState<Building | null>(null);
  const [options, setOptions] = useState<Option[] | null>(null);
  const [rules, setRules] = useState<Rules | null>(null);
  const [view, setView] = useState("today");
  const [picked, setPicked] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [planning, setPlanning] = useState(false);
  const [planError, setPlanError] = useState("");
  const router = useRouter();

  useEffect(() => {
    Promise.all([getJson<Building>("/api/demo"), getJson<Rules>("/api/rules")])
      .then(([b, r]) => { demo.current = b; setBuilding(b); setRules(r); setPicked(b.flats[0].id); })
      .catch(() => setError(true));
  }, []);

  const isValid = building !== null && valid(building);

  useEffect(() => {
    if (!building || !isValid) return;
    const stop = new AbortController(); // a newer edit cancels an older answer
    post<{ options: Option[] }>("/api/evaluate", building, stop.signal)
      .then((r) => { setOptions(r.options); setError(false); })
      .catch(() => { if (!stop.signal.aborted) setError(true); });
    return () => stop.abort();
  }, [building, isValid]);

  if (!building || !options || !rules) {
    return <main className="loading">{error ? "The calculator isn't running. Start the backend, then reload." : "Loading the building…"}</main>;
  }

  const option = options.find((o) => o.id === view) ?? null;
  const shown = option ?? options[0]; // "today" explains flats using the layout as it is
  const flat = building.flats.find((f) => f.id === picked) ?? building.flats[0];
  const floors = [...new Set(building.flats.map((f) => f.floor))].sort((a, b) => b - a);
  const change = (next: Flat) => setBuilding({ ...building, flats: building.flats.map((f) => (f.id === next.id ? next : f)) });
  const people = options[0].people;
  const makePlan = async () => {
    setPlanning(true);
    setPlanError("");
    try {
      const plan = await post<{ id: string }>("/api/cases", { building, option: view });
      router.push(`/plan?case=${plan.id}`);
    } catch (e) {
      setPlanError((e as Error).message);
      setPlanning(false);
    }
  };
  // People over in one flat who would fit in spare places in another.
  const elsewhere = option ? option.flats.reduce((n, f) => n + f.over, 0) - option.over : 0;

  return (
    <>
      <header>
        <p className="brand">Everyone Housed</p>
        <p className="tag">Invented building and residents</p>
      </header>
      <main>
        <section className="top">
          <h1 aria-live="polite">
            {option
              ? option.over > 0
                ? <><em>{option.limit}</em> of {people} people could stay</>
                : <>All <em>{people}</em> people could stay</>
              : <><em>{people}</em> people live here today</>}
          </h1>
          <p className="sub">
            {option
              ? <>{option.over > 0 ? `${option.over} would need a bed somewhere else. ` : ""}{works(option)}.{elsewhere > 0 && ` Assumes ${elsewhere} can move to another flat in the building.`}</>
              : <>The rooms as they are allow about {options[0].limit}.</>}
          </p>
          <div className="views" role="group" aria-label="Choose a layout">
            <button aria-pressed={view === "today"} onClick={() => setView("today")}><span>Today</span><b>{people}</b><small>living here</small></button>
            {options.map((o) => (
              <button key={o.id} aria-pressed={view === o.id} onClick={() => setView(o.id)}>
                <span>{o.label}</span><b>{o.limit}</b><small>bed limit</small>
              </button>
            ))}
          </div>
          <div className="next">
            <button className="primary" onClick={makePlan} disabled={!option || !isValid || planning}>
              {planning ? "Planning works and moves…" : "Plan the works and moves"}
            </button>
            <span>{planError || (option ? "" : "Choose a layout first.")}</span>
          </div>
        </section>

        {(error || !isValid) && (
          <p className="alert" role="alert">
            {!isValid ? "Fill in every measurement. Areas must be above 0, and counts must be whole numbers. The results below are from the last complete set."
              : "The calculator stopped responding. The results below may be out of date."}
          </p>
        )}

        <div className="work">
          <section className="map" aria-label="Building map">
            <ul className="legend">
              <li><i className="dot" /> {option ? "Person within the limit" : "Person"}</li>
              {option && <li><i className="dot over" /> Person over the limit</li>}
              {option && option.flats.some((f) => f.people < f.limit) && <li><i className="dot open" /> Free place</li>}
              {option && <li className="note">Dots show how many, not who.</li>}
            </ul>
            <div className="tower">
              {floors.map((n) => (
                <div className="floor" key={n}>
                  <span className="floor-no">Floor {n}</span>
                  {building.flats.filter((f) => f.floor === n).map((f) => (
                    <FlatPlan key={f.id} flat={f} result={option?.flats.find((r) => r.id === f.id) ?? null}
                      selected={f.id === flat.id} onSelect={() => setPicked(f.id)} />
                  ))}
                </div>
              ))}
              <div className="floor ground"><span className="floor-no">Ground</span><span>Dining and recreation hall</span><span>Laundry</span></div>
            </div>
            <button className="reset" onClick={() => demo.current && setBuilding(demo.current)} disabled={building === demo.current}>Undo all measurement changes</button>
          </section>
          <FlatPanel flat={flat} result={shown.flats.find((f) => f.id === flat.id)!} rules={rules} onChange={change} />
        </div>

        <footer>
          <p><b>This is an estimate, not a permit.</b> An engineering office must confirm the measurements, the rounding, and whether a living room can be converted or a bathroom fitted. New bathrooms are assumed to fit without shrinking other rooms.</p>
          <p>It checks room space, kitchens, toilets and showers only. It does not check fire safety, the street, or the building's hall and laundry. Buildings for individuals, rules in force from 8 September 2026.</p>
        </footer>
      </main>
    </>
  );
}
