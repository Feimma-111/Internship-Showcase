import assert from "node:assert/strict";
import { test } from "node:test";
import { deadlineOf } from "../src/deadline.ts";
import { countPlaces, learnCities, placesOf } from "../src/places.ts";
import { FRESH, isNarrowed, loadSession, parseSession, saveSession } from "../src/session.ts";

const ids = (location: string, cities?: Map<string, string>) => placesOf(location, cities).map((p) => p.id).sort();

test("places: the ways trackers write a location", () => {
  assert.deepEqual(ids("Austin, TX, USA | Remote in USA"), ["remote", "us", "us-tx"]);
  assert.deepEqual(ids("USA-WA-Renton"), ["us", "us-wa"]);
  assert.deepEqual(ids("Atlanta, Georgia"), ["us", "us-ga"]);
  assert.deepEqual(ids("Jersey City, NJ, United States"), ["us", "us-nj"]);
  assert.deepEqual(ids("Vancouver, BC, Canada"), ["canada"]);
  assert.deepEqual(ids("London, UK | Singapore"), ["singapore", "united-kingdom"]);
  assert.deepEqual(ids("Remote | Anywhere"), ["remote"]);
  assert.deepEqual(ids(""), []);
  assert.deepEqual(ids("Somewhere"), []);
});

test("places: a bare city uses the state other locations give it", () => {
  const cities = learnCities(["Seattle, WA, USA | Los Angeles, CA, USA", "Redmond, WA"]);
  assert.deepEqual(ids("Seattle", cities), ["us", "us-wa"]);
  assert.deepEqual(ids("Redmond, USA", cities), ["us", "us-wa"]);
  assert.deepEqual(ids("LA", cities), ["us", "us-ca"]);   // the city, not Louisiana
});

test("places: an application counts once per place", () => {
  const counted = countPlaces([placesOf("Seattle, WA | Bellevue, WA"), placesOf("Canada")]);
  assert.deepEqual(counted.map((p) => [p.id, p.count]), [["canada", 1], ["us", 1], ["us-wa", 1]]);
});

test("deadlines: labels, the 48-hour line, and what's passed", () => {
  const now = new Date(2026, 9, 1, 12, 0);
  const at = (due: string) => deadlineOf(due, now);
  assert.equal(at("2026-10-01").label, "today");
  assert.equal(at("2026-10-01T12:45").label, "45m");
  assert.equal(at("2026-10-02T17:00").label, "29h");
  assert.equal(at("2026-10-08").label, "7d");
  assert.equal(at("2026-10-01T09:00").label, "passed");
  assert.equal(at("2026-09-29").label, "2d ago");
  assert.equal(at("2026-10-03T11:59").critical, true);
  assert.equal(at("2026-10-03T12:00").critical, false);
  assert.equal(at("2026-09-29").critical, false);
  assert.equal(at("2026-12-01").fraction, 1);
  assert.equal(at("2026-09-29").fraction, 0);
});

test("session: saved and restored, one part at a time", () => {
  const box = new Map<string, string>();
  const storage = { getItem: (k: string) => box.get(k) ?? null, setItem: (k: string, v: string) => void box.set(k, v) };
  assert.deepEqual(loadSession(storage), FRESH);
  saveSession({ view: "table", place: "us-wa" }, storage);
  saveSession({ page: "ghosted" }, storage);
  assert.deepEqual(loadSession(storage), { ...FRESH, view: "table", place: "us-wa", page: "ghosted" });
});

test("session: bad or outdated values fall back", () => {
  assert.deepEqual(parseSession("not json"), FRESH);
  assert.deepEqual(parseSession("null"), FRESH);
  assert.deepEqual(parseSession('{"view":"gantt","filter":7,"compact":"yes","query":"globex"}'), { ...FRESH, query: "globex" });
  const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  assert.deepEqual(loadSession(blocked), FRESH);
  assert.doesNotThrow(() => saveSession({ query: "x" }, blocked));
});

test("session: only a narrowed list is announced", () => {
  assert.equal(isNarrowed({ ...FRESH, view: "table", compact: true }), false);
  assert.equal(isNarrowed({ ...FRESH, query: " " }), false);
  assert.equal(isNarrowed({ ...FRESH, place: "remote" }), true);
});
