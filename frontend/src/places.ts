// Countries, US states and "Remote" out of free-text locations, for the place filter.
// Handles what trackers write: "Austin, TX, USA | Remote in USA", "USA-WA-Renton", "Seattle".

export interface Place { id: string; label: string; kind: "country" | "state" | "remote" }

const STATES: Record<string, string> = {
  AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado", CT: "Connecticut",
  DE: "Delaware", DC: "Washington, DC", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois",
  IN: "Indiana", IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland",
  MA: "Massachusetts", MI: "Michigan", MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana",
  NE: "Nebraska", NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico", NY: "New York",
  NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania",
  RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas", UT: "Utah",
  VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming",
};
const STATE_BY_NAME = Object.fromEntries(Object.entries(STATES).map(([code, name]) => [name.toLowerCase(), code]));
const US = new Set(["usa", "us", "u.s.", "u.s.a.", "united states", "united states of america"]);
const SAME_COUNTRY: Record<string, string> = {
  uk: "United Kingdom", england: "United Kingdom", scotland: "United Kingdom", "great britain": "United Kingdom",
  uae: "United Arab Emirates", korea: "South Korea",
};
// Countries that turn up with no city in front of them. After a comma, any last part counts as the country.
const COUNTRIES = new Set(["canada", "united kingdom", "ireland", "germany", "france", "netherlands", "switzerland",
  "spain", "italy", "poland", "sweden", "denmark", "norway", "finland", "israel", "india", "china", "taiwan", "japan",
  "south korea", "singapore", "hong kong", "australia", "new zealand", "brazil", "mexico", "united arab emirates"]);
const CITY_ALIASES: Record<string, string> = { la: "los angeles", nyc: "new york", "new york city": "new york", sf: "san francisco" };

const UNITED_STATES: Place = { id: "us", label: "United States", kind: "country" };
const REMOTE: Place = { id: "remote", label: "Remote", kind: "remote" };
const state = (code: string): Place => ({ id: `us-${code.toLowerCase()}`, label: STATES[code], kind: "state" });
const country = (name: string): Place => {
  const label = SAME_COUNTRY[name.toLowerCase()] ?? name;
  return { id: label.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-"), label, kind: "country" };
};
const stateCode = (text: string): string | undefined =>
  STATES[text.toUpperCase()] ? text.toUpperCase() : STATE_BY_NAME[text.toLowerCase()];

/** City → state, learned from the locations that spell it out ("Seattle, WA"), so a bare "Seattle" works too. */
export function learnCities(locations: string[]): Map<string, string> {
  const cities = new Map<string, string>();
  for (const part of locations.flatMap((l) => l.split("|"))) {
    const bits = part.split(",").map((b) => b.trim());
    if (bits.length > 1 && US.has(bits[bits.length - 1].toLowerCase())) bits.pop();
    const code = bits.length > 1 ? stateCode(bits[bits.length - 1]) : undefined;
    if (code) cities.set(bits[bits.length - 2].toLowerCase(), code);
  }
  return cities;
}

export function placesOf(location: string, cities: Map<string, string> = new Map()): Place[] {
  const found = new Map<string, Place>();
  const add = (p: Place) => found.set(p.id, p);
  const addState = (code: string) => { add(UNITED_STATES); add(state(code)); };

  for (const raw of location.split("|")) {
    const part = raw.trim();
    if (!part) continue;
    if (/\bremote\b|^anywhere$/i.test(part)) {
      add(REMOTE);
      if (/\b(usa|us|united states)\b/i.test(part)) add(UNITED_STATES);
      continue;
    }
    const dashed = /^(?:USA?)-([A-Z]{2})\b/.exec(part);
    if (dashed && STATES[dashed[1]]) { addState(dashed[1]); continue; }

    const bits = part.split(",").map((b) => b.trim()).filter(Boolean);
    const last = bits[bits.length - 1] ?? "";
    const city = (name: string) => cities.get(CITY_ALIASES[name.toLowerCase()] ?? name.toLowerCase());
    if (US.has(last.toLowerCase())) {
      add(UNITED_STATES);
      const before = bits[bits.length - 2] ?? "";
      const code = (bits.length > 2 ? stateCode(before) : undefined) ?? city(before) ?? stateCode(before);
      if (code) addState(code);
    } else if (bits.length > 1) {
      const code = stateCode(last);
      if (code) addState(code);
      else add(country(last));
    } else if (COUNTRIES.has((SAME_COUNTRY[last.toLowerCase()] ?? last).toLowerCase())) {
      add(country(last));
    } else {
      const code = city(last);
      if (code) addState(code);
    }
  }
  return [...found.values()];
}

export interface PlaceCount extends Place { count: number }

/** Every place in these locations, most common first. */
export function countPlaces(lists: Place[][]): PlaceCount[] {
  const counts = new Map<string, PlaceCount>();
  for (const p of lists.flat()) {
    const seen = counts.get(p.id);
    if (seen) seen.count += 1;
    else counts.set(p.id, { ...p, count: 1 });
  }
  return [...counts.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}
