export type LimitKey = "bedrooms" | "kitchen" | "toilets" | "showers";

export type Room = { id: string; name: string; kind: "bedroom" | "living"; area_m2: number; people: number };
export type Flat = {
  id: string; floor: number; rooms: Room[];
  kitchen_m2: number; full_baths: number; toilets: number; showers: number;
};
export type Building = { name: string; flats: Flat[] };

export type FlatResult = {
  id: string; people: number; limit: number; limits: Record<LimitKey, number>; decided_by: LimitKey[];
  over: number; uses_living: boolean; added_baths: number;
  rooms: { id: string; places: number; beds: number }[];
};
export type Option = {
  id: string; label: string; limit: number; people: number; over: number;
  living_changes: number; bath_changes: number; flats: FlatResult[];
};
export type Rules = { version: string; guide: string; rules: Record<LimitKey, { text: string; source: string }> };

export const LIMIT_NAME: Record<LimitKey, string> = {
  bedrooms: "Bedroom space", kitchen: "Kitchen", toilets: "Toilets", showers: "Showers",
};
