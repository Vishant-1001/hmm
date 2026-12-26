import { useState } from "react";
import { type Job, type Plan, dateOf } from "./types";

type Kind = "delay" | "lose_beds" | "unsafe_room";

/** Report a delay, lost beds or an unsafe room. Each one rebuilds the plan. */
export function Problems({ plan, job, busy, send }: { plan: Plan; job: Job | null; busy: boolean; send: (event: object, label: string) => void }) {
  const [kind, setKind] = useState<Kind>("delay");
  const [n, setN] = useState(7);
  const outside = plan.outside.filter((o) => o.permit_checked && o.beds > 0);
  const rooms = plan.flats.flatMap((f) => f.rooms.filter((r) => !r.closed).map((r) => ({ key: `${f.id}|${r.id}`, label: `Flat ${f.id}, ${r.name.toLowerCase()}` })));
  const [picked, setPicked] = useState({ outside: "", room: "" });
  const out = outside.find((o) => o.id === picked.outside) ?? outside[0];
  const room = rooms.find((r) => r.key === picked.room) ?? rooms[0];
  const max = kind === "delay" ? 60 : (out?.beds ?? 0);
  const okNumber = Number.isInteger(n) && n >= 1 && n <= max;
  const ready = kind === "delay" ? !!job && job.status !== "done" && okNumber : kind === "lose_beds" ? !!out && okNumber : !!room;

  const report = () => {
    if (kind === "delay") send({ type: "delay", job: job!.id, days: n }, "Rebuilding the plan…");
    else if (kind === "lose_beds") send({ type: "lose_beds", outside: out.id, beds: n }, "Finding new beds…");
    else {
      const [flat, id] = room.key.split("|");
      if (confirm(`Close ${room.label} as unsafe? Everyone in it must leave tonight.`)) send({ type: "unsafe_room", flat, room: id }, "Finding new beds…");
    }
  };

  const count = (label: string) => (
    <label className="field"><span>{label}</span>
      <input type="number" min={1} max={max} step={1} value={Number.isNaN(n) ? "" : n} onChange={(e) => setN(e.target.valueAsNumber)} /></label>
  );

  return (
    <>
      <h2>Report a problem</h2>
      <div className="problem">
        <label className="field"><span>What happened</span>
          <select value={kind} onChange={(e) => { setKind(e.target.value as Kind); setN(e.target.value === "delay" ? 7 : 1); }}>
            <option value="delay">Work is delayed</option>
            <option value="lose_beds">Outside beds are lost</option>
            <option value="unsafe_room">A room is unsafe</option>
          </select></label>
        {kind === "delay" && (
          <>
            <p>{job
              ? <>Flat {job.flat}, {job.kind === "living" ? "living room into bedroom" : "new bathroom"}. {job.start === null ? "Can't go ahead for now." : `${dateOf(plan, job.start)} to ${dateOf(plan, job.end!)}, ${job.status}.`}</>
              : plan.jobs.length ? "Choose a work bar on the timeline." : "This layout has no works."}</p>
            {job && count("Extra days")}
          </>
        )}
        {kind === "lose_beds" && (out ? (
          <>
            <label className="field"><span>Building</span>
              <select value={out.id} onChange={(e) => setPicked({ ...picked, outside: e.target.value })}>{outside.map((o) => <option key={o.id} value={o.id}>{o.name}, {o.beds} beds</option>)}</select></label>
            {count("Beds lost")}
          </>
        ) : <p>No checked beds are left.</p>)}
        {kind === "unsafe_room" && (
          <label className="field"><span>Room</span>
            <select value={room?.key} onChange={(e) => setPicked({ ...picked, room: e.target.value })}>{rooms.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</select></label>
        )}
        <button className="primary" disabled={busy || !ready} onClick={report}>Report and replan</button>
      </div>
    </>
  );
}
