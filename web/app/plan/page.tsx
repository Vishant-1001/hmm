"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getJson, plural, post } from "../api";
import { Problems } from "./Problems";
import { Timeline } from "./Timeline";
import { type Plan, type Resident, dateOf, placeName } from "./types";

function moveText(plan: Plan, r: Resident) {
  const x = r.moves[0];
  const when = dateOf(plan, x.day);
  const to = placeName(plan, x.to);
  if (x.kind === "room") return `Changes room inside flat ${x.to} on ${when}`;
  if (x.kind === "temporary") return `Stays at ${to} from ${when}, until ${dateOf(plan, r.moves.find((m) => m.day > x.day && m.kind !== "room")!.day)}`;
  if (x.kind === "return") return `Returns to flat ${x.to} on ${when}`;
  return `Moves to ${to} for good on ${when}`;
}

function effect(plan: Plan, r: Resident) {
  const o = plan.outside.find((p) => p.id === r.moves[0].to);
  if (!o) return "";
  const rent = o.rent - r.rent, trip = r.minutes[o.id] - r.minutes.home;
  const say = (n: number, more: string, less: string, same: string) => (n === 0 ? same : n > 0 ? more : less);
  return [
    say(rent, `AED ${rent} more rent`, `AED ${-rent} less rent`, "same rent"),
    say(trip, `${trip} min longer to work`, `${-trip} min shorter to work`, "same trip to work"),
  ].join(", ");
}

export default function PlanPage() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [all, setAll] = useState(false);

  const load = () => getJson<Plan>(`/api/cases/${encodeURIComponent(new URLSearchParams(location.search).get("case") ?? "none")}`)
    .then((p) => setPlan((old) => (old && old.version >= p.version ? old : p)));
  useEffect(() => {
    load().catch((e) => setError(e.message));
    const t = setInterval(() => load().catch(() => {}), 3000); // residents answer on their own phones
    return () => clearInterval(t);
  }, []);

  if (!plan) {
    return <main className="loading"><p>{error || "Loading the plan…"}</p>{error && <Link href="/">Back to the bed limits</Link>}</main>;
  }

  const send = async (event: object, label: string) => {
    setBusy(label);
    setError("");
    try {
      setPlan(await post<Plan>(`/api/cases/${plan.id}/events`, { version: plan.version, event }));
    } catch (e) {
      setError((e as Error).message);
      load().catch(() => {});
    }
    setBusy("");
  };

  const job = plan.jobs.find((j) => j.id === jobId) ?? null;
  const asked = plan.residents.filter((r) => r.moves.length && !r.answered).sort((a, b) => a.moves[0].day - b.moves[0].day || a.id.localeCompare(b.id));
  const nextDay = Math.min(...[...plan.jobs.flatMap((j) => [j.start, j.end]), ...plan.residents.flatMap((r) => r.moves.map((m) => m.day))]
    .filter((d): d is number => d !== null && d > plan.today));
  const finished = plan.today >= plan.finish && !plan.residents.some((r) => r.moves.length);
  const shortage = Object.entries(plan.beds_needed);
  const blocked = plan.jobs.filter((j) => j.status === "blocked");
  const questions = Object.entries(plan.questions);
  const canAct = !busy && plan.approved;
  const last = plan.log[0];

  return (
    <>
      <header>
        <p className="brand">Everyone Housed</p>
        <p className="tag">Invented building, residents, beds and work times</p>
      </header>
      <main>
        <section className="top">
          <Link href="/">Back to the bed limits</Link>
          <h1 className="plan-title"><em>{plan.people - plan.leaving - plan.no_bed_at_end - Object.values(plan.still_over).reduce((a, b) => a + b, 0)}</em> stay, <em>{plan.leaving}</em> move to another building</h1>
          <p className="sub">
            {finished ? "Everything in this plan is done." : `Works and moves finish on ${dateOf(plan, plan.finish)}, `}
            {!finished && (plan.late_days ? `${plural(plan.late_days, "day")} after the target.` : `${plural(plan.target_day - plan.finish, "day")} before the target.`)}
          </p>
          <dl className="facts">
            <div className={plan.nights_without_bed ? "bad" : ""}><dt>Nights without a bed</dt><dd>{plan.nights_without_bed}</dd></div>
            <div className={shortage.length ? "bad" : ""}><dt>Permitted beds still needed</dt><dd>{shortage.length ? shortage.map(([g, n]) => `${n} for ${g}`).join(", ") : 0}</dd></div>
            <div><dt>Waiting for an answer</dt><dd>{asked.length}</dd></div>
            <div><dt>Today</dt><dd>{dateOf(plan, plan.today)}</dd></div>
          </dl>
        </section>

        {!plan.approved && (
          <div className="approve">
            <p><b>Waiting for the owner.</b> Residents can&apos;t see or answer their offers until the owner approves this plan.</p>
            <button className="primary" disabled={!!busy} onClick={() => send({ type: "approve" }, "Saving the approval…")}>Approve this plan</button>
          </div>
        )}
        {plan.no_bed_now > 0 && <p className="alert" role="alert"><b>{plural(plan.no_bed_now, "person has", "people have")} no bed tonight.</b> Arrange emergency accommodation now. {plan.no_bed_at_end > 0 ? `The plan can't find a bed for ${plan.no_bed_at_end}.` : "The plan has a bed for each of them below."}</p>}
        {questions.length > 0 && (
          <ul className="questions">
            {questions.map(([id, q]) => (
              <li key={id}><span><b>{id} asked for a person:</b> {q}</span>
                <button disabled={!!busy} onClick={() => send({ type: "answered", resident: id }, "Saving…")}>I&apos;ve answered</button></li>
            ))}
          </ul>
        )}

        <p className={error ? "alert" : "status"} role="status">
          {error || busy || <><b>{last.text}</b> {last.result}</>}
        </p>
        {blocked.length > 0 && <p className="alert">Work can&apos;t go ahead in flat {blocked.map((j) => j.flat).join(", ")}, because of a refusal, too few beds or an unsafe room. {blocked.length === 1 ? "That flat keeps its" : "Those flats keep their"} lower limit.</p>}

        <div className="work">
          <section aria-label="Timeline">
            <div className="time-controls">
              <button className="primary" disabled={!canAct || finished} onClick={() => send({ type: "advance", to_day: Number.isFinite(nextDay) ? nextDay : plan.today + 1 }, "Moving time forward…")}>Go to the next event</button>
              <button disabled={!canAct || finished} onClick={() => send({ type: "advance", to_day: plan.today + 7 }, "Moving time forward…")}>Forward 7 days</button>
              <Link className="button" href={`/engineer?case=${plan.id}`}>Engineer file</Link>
            </div>
            <Timeline plan={plan} selected={jobId} onSelect={setJobId} />
          </section>

          <aside className="panel">
            <Problems plan={plan} job={job} busy={!!busy} send={send} />

            <h2>Residents to ask</h2>
            {asked.length === 0 ? <p>No one is waiting to be asked.</p> : (
              <>
                <ul className="asks">
                  {(all ? asked : asked.slice(0, 5)).map((r) => (
                    <li key={r.id}>
                      <span className="ask-head"><b>{r.id}</b><a href={`/resident?link=${plan.id}.${r.key}`} target="_blank">Open their page</a></span>
                      <span>{moveText(plan, r)}</span>
                      {effect(plan, r) && <small>{effect(plan, r)}</small>}
                      <span className="answers">
                        <button disabled={!!busy || (!plan.approved && r.place !== "none")} onClick={() => send({ type: "accept", resident: r.id }, "Saving the answer…")}>Yes</button>
                        <button disabled={!!busy} onClick={() => send({ type: "refuse", resident: r.id, scope: "this" }, "Rebuilding the plan…")}>Not this move</button>
                        <button disabled={!!busy} onClick={() => send({ type: "refuse", resident: r.id, scope: "any" }, "Rebuilding the plan…")}>No move at all</button>
                      </span>
                    </li>
                  ))}
                </ul>
                {asked.length > 5 && <button className="reset" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${asked.length}`}</button>}
                <button className="wide" disabled={!canAct} onClick={() => send({ type: "accept_all" }, "Saving the answers…")}>Demo: everyone says yes</button>
              </>
            )}

            <h2>What happened</h2>
            <ol className="log">
              {plan.log.map((l, i) => <li key={plan.log.length - i}><small>{dateOf(plan, l.day)}</small><span>{l.text} {l.result}</span></li>)}
            </ol>
          </aside>
        </div>

        <footer>
          <p><b>This is a draft for the owner and an engineer, not permission to start.</b> It assumes the building permit is ready on {dateOf(plan, 0)}, two work crews, and that people can stay in their bedrooms while other rooms are worked on.</p>
          <p>A lawyer should confirm that residents may move between flats before the shared housing permit is issued.</p>
        </footer>
      </main>
    </>
  );
}
