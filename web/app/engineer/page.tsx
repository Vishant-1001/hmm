"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getJson } from "../api";
import { type Job, dateOf } from "../plan/types";
import type { Flat } from "../types";

type File = {
  id: string; start_date: string; crews: number; approved: boolean; limit_after: number;
  flats: (Omit<Flat, "rooms"> & { rooms: (Flat["rooms"][number] & { closed: boolean })[]; people_now: number; limit_now: number; limit_after: number; jobs: Job[] })[];
};

const CIRCULAR = "https://www.dm.gov.ae/documents/circular-1-3-1/";
const GUIDE = "https://www.dm.gov.ae/documents/circular-1-3-1-1/";

export default function EngineerPage() {
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const id = encodeURIComponent(new URLSearchParams(location.search).get("case") ?? "none");
    getJson<File>(`/api/cases/${id}/engineer`).then(setFile).catch((e) => setError(e.message));
  }, []);
  if (!file) return <main className="loading">{error || "Loading the file…"}</main>;

  const checks = [
    ["The owner controls the whole building, and all of it will be shared housing", "Circular, item 9"],
    ["The building is for individuals only, with no families", "Circular, item 10"],
    ["The area is approved, and the street is not one of the banned ones", "Guide 3.3"],
    ["There is a dining and recreation hall, and laundry and drying space", "Guide 4.2"],
    [`Bicycle parking for at least ${Math.ceil(file.limit_after / 10)} (10% of ${file.limit_after} residents)`, "Guide 4.4"],
    ["No open building violations or unapproved changes of use", "Circular, item 1"],
    ["Civil Defence has approved the fire systems, and SIRA the CCTV", "Municipality announcement"],
  ];
  const questions = [
    "Are all measurements below correct?",
    "Is it right to round each bedroom down on its own, so 16 m² holds 3 people?",
    "Can each living room marked below become a bedroom?",
    "Can each new bathroom fit without making another room smaller?",
    "Can people keep sleeping in the bedrooms while other rooms are worked on?",
    "Are the work times realistic?",
  ];

  return (
    <main className="paper">
      <p className="no-print paper-nav"><Link href={`/plan?case=${file.id}`}>Back to the plan</Link><button className="primary" onClick={() => print()}>Print or save as PDF</button></p>
      <h1>Draft file for the engineering office</h1>
      <p><b>Everything here must be checked by the engineering office, which prepares and files the application on Build in Dubai.</b> The building and all numbers are invented for a demo. {file.approved ? "The owner has approved this plan." : "The owner has not approved this plan yet."}</p>

      <h2>Rooms and works</h2>
      <div className="scroll">
        <table>
          <thead><tr><th>Flat</th><th>Rooms</th><th>Kitchen</th><th>Full baths</th><th>Separate toilets, showers</th><th>People now</th><th>Limit now</th><th>Works</th><th>Limit after</th></tr></thead>
          <tbody>
            {file.flats.map((f) => (
              <tr key={f.id}>
                <th>{f.id}</th>
                <td>{f.rooms.map((r) => <div key={r.id}>{r.name}: {r.area_m2} m²{r.closed && <b> (closed as unsafe)</b>}</div>)}</td>
                <td>{f.kitchen_m2} m²</td><td>{f.full_baths}</td><td>{f.toilets}, {f.showers}</td><td>{f.people_now}</td><td>{f.limit_now}</td>
                <td>{f.jobs.length === 0 ? "None" : f.jobs.map((j) => <div key={j.id}>{j.kind === "living" ? "Living room into bedroom" : "New bathroom"}: {j.start === null ? "can't go ahead for now" : `${dateOf(file, j.start)} to ${dateOf(file, j.end!)}`}</div>)}</td>
                <td>{f.limit_after}</td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr><th colSpan={8}>Estimated limit for the building after works</th><td>{file.limit_after}</td></tr></tfoot>
        </table>
      </div>

      <h2>To confirm before filing</h2>
      <ul className="checks">{checks.map(([c, s]) => <li key={c}><i /> <span>{c}. <small>{s}</small></span></li>)}</ul>

      <h2>Questions for the engineer</h2>
      <ol>{questions.map((q) => <li key={q}>{q}</li>)}</ol>

      <h2>Order of approval</h2>
      <p>Building permit, then works, then completion certificate, then shared housing permit (Circular, items 2 and 6). The plan assumes the building permit is ready on {dateOf(file, 0)} and that {file.crews} crews work at once.</p>
      <p>Sources: <a href={CIRCULAR}>Dubai Municipality Circular 1-3-1</a> and its <a href={GUIDE}>technical guide</a>.</p>
    </main>
  );
}
