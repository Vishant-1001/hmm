import { plural } from "../api";
import { type Move, type Plan, dateOf } from "./types";

type Mark = { day: number; out: number; in: number };

/** People leaving and entering each flat, grouped by day. Room changes are left out. */
function marksFor(plan: Plan, flat: string): Mark[] {
  const days = new Map<number, Mark>();
  const add = (m: Move, way: "in" | "out") => {
    const k = days.get(m.day) ?? { day: m.day, in: 0, out: 0 };
    k[way] += 1;
    days.set(m.day, k);
  };
  for (const r of plan.residents) {
    let here = r.home;
    for (const m of [...r.past, ...r.moves]) {
      if (m.kind === "room") continue;
      if (here === flat) add(m, "out");
      if (m.to === flat) add(m, "in");
      here = m.to;
    }
  }
  return [...days.values()].sort((a, b) => a.day - b.day);
}

/** Nudge labels on neighbouring days apart so none covers another. The title keeps the exact day. */
function spread(marks: Mark[], end: number) {
  let free = 0;
  return marks.map((m) => {
    const left = Math.max((m.day / end) * 100, free);
    free = left + (m.in && m.out ? 8 : 4);
    return { m, left };
  });
}

export function Timeline({ plan, selected, onSelect }: { plan: Plan; selected: string | null; onSelect: (id: string) => void }) {
  const end = Math.max(plan.finish, plan.today) + 7;
  const at = (day: number) => `${(day / end) * 100}%`;
  const step = [7, 14, 28, 56].find((s) => end / s <= 9) ?? 112;
  const ticks = Array.from({ length: Math.floor(end / step) + 1 }, (_, i) => i * step).filter((d) => d / end < 0.95);

  return (
    <div className="timeline">
      <ul className="legend">
        <li><i className="key living" /> Living room into bedroom</li>
        {plan.jobs.some((j) => j.kind === "bath") && <li><i className="key bath" /> New bathroom</li>}
        <li><i className="mark">2↑</i> People leaving a flat</li>
        <li><i className="mark in">2↓</i> People arriving</li>
      </ul>
      <div className="scroll">
        <div className="grid">
          <div className="t-row axis"><span className="t-label" /><span className="lane">{ticks.map((d) => <i key={d} style={{ left: at(d) }}>{dateOf(plan, d)}</i>)}</span></div>
          {plan.flats.map((f) => (
            <div className="t-row" key={f.id}>
              <span className="t-label"><b>{f.id}</b><small>{f.people} now</small></span>
              <span className="lane">
                {plan.jobs.filter((j) => j.flat === f.id && j.start !== null).map((j) => (
                  <button key={j.id} className={`bar-job ${j.kind} ${j.status}`} aria-pressed={selected === j.id} onClick={() => onSelect(j.id)}
                    style={{ left: at(j.start!), width: at(j.end! - j.start!) }}
                    aria-label={`Flat ${f.id}, ${j.kind === "living" ? "living room into bedroom" : "new bathroom"}, ${dateOf(plan, j.start!)} to ${dateOf(plan, j.end!)}, ${j.status}`} />
                ))}
                {spread(marksFor(plan, f.id), end).map(({ m, left }) => (
                  <span key={m.day} className="marks" style={{ left: `${left}%` }} title={`${dateOf(plan, m.day)}: ${m.out} leaving, ${m.in} arriving`}>
                    {m.out > 0 && <i className="mark">{m.out}↑</i>}
                    {m.in > 0 && <i className="mark in">{m.in}↓</i>}
                  </span>
                ))}
                <span className="now" style={{ left: at(plan.today) }} />
              </span>
            </div>
          ))}
          <p className="t-head">Beds in other buildings</p>
          {plan.outside.map((o) => (
            <div className="t-row out" key={o.id}>
              <span className="t-label"><b>{o.name}</b><small>{plural(o.beds, "bed")}, {o.group}</small></span>
              {o.permit_checked ? (
                <span className="lane" role="img" aria-label={`${o.name}: up to ${Math.max(0, ...o.used)} of ${o.beds} beds used`}>
                  {o.from_day > plan.today && <span className="shut" style={{ left: at(plan.today), width: at(o.from_day - plan.today) }}>Opens {dateOf(plan, o.from_day)}</span>}
                  {o.used.map((n, i) => n > 0 && <i key={i} className="use" style={{ left: at(plan.today + i), width: `calc(${at(1)} + 1px)`, height: `${(n / o.beds) * 100}%` }} />)}
                  <span className="now" style={{ left: at(plan.today) }} />
                </span>
              ) : <span className="lane unused">Not used. Its permit hasn&apos;t been checked.</span>}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
