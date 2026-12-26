export type Move = { day: number; kind: "leave" | "temporary" | "return" | "other_flat" | "room"; to: string; room: string | null };
export type Job = { id: string; flat: string; kind: "living" | "bath"; days: number; start: number | null; end: number | null; status: "waiting" | "running" | "done" | "blocked" };
export type Resident = { id: string; key: string; home: string; place: string; rent: number; minutes: Record<string, number>; moves: Move[]; past: Move[]; answered: boolean };
export type Outside = { id: string; name: string; group: string; beds: number; from_day: number; rent: number; permit: string; permit_checked: boolean; used: number[] };
export type Plan = {
  id: string; version: number; start_date: string; today: number; target_day: number; finish: number; late_days: number;
  people: number; leaving: number; nights_without_bed: number; no_bed_at_end: number; no_bed_now: number; approved: boolean; questions: Record<string, string>; beds_needed: Record<string, number>; still_over: Record<string, number>;
  jobs: Job[]; outside: Outside[]; residents: Resident[];
  flats: { id: string; floor: number; group: string; people: number; rooms: { id: string; name: string; closed: boolean }[] }[];
  log: { day: number; text: string; result: string }[];
};

/** Days are counted in UTC, so a clock change can never shift a date. */
export function dateOf(plan: { start_date: string }, day: number) {
  const d = new Date(`${plan.start_date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + day);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
}

export const placeName = (plan: Plan, id: string) => plan.outside.find((o) => o.id === id)?.name ?? (id === "none" ? "no bed" : `flat ${id}`);
