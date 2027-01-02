import { afterEach, describe, expect, it, vi } from "vitest";

import { formatLocale, Formatter } from "@/lib/format";

// Thursday 17/12/26, 14:30 in Paris
const AT = "2026-12-17T13:30:00Z";
const ZONE = "Europe/Paris";
// Intl puts narrow and non-breaking spaces where a locale wants them
const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, " ");

describe("the formatter", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([
    ["en-US", "02:30 PM", "12/17/26", "€1,470.50", "€30", 7],
    ["en-GB", "14:30", "17/12/26", "€1,470.50", "€30", 1],
    ["fr-FR", "14:30", "17/12/26", "1 470,50 €", "30 €", 1],
    ["de-DE", "14:30", "17.12.26", "1.470,50 €", "30 €", 1],
  ])("writes as %s does", (locale, time, date, amount, whole, firstDay) => {
    const format = new Formatter(locale, ZONE);
    expect([
      format.time(AT),
      format.date(AT),
      plain(format.amount(1470.5, "EUR")),
      plain(format.amount(30, "EUR")),
      format.firstDayOfWeek(),
    ]).toEqual([time, date, amount, whole, firstDay]);
  });

  it("writes what models cost in dollars, for any locale", () => {
    const format = new Formatter("en-GB", ZONE);
    expect([0, 0.004, 0.4, 13.9, 20].map((cost) => format.dollars(cost))).toEqual([
      "$0",
      "under $0.01",
      "$0.40",
      "$13.90",
      "$20",
    ]);
    // A price keeps two figures however small it is
    expect([0.0533, 0.4, 5.333].map((price) => format.price(price))).toEqual([
      "$0.053",
      "$0.40",
      "$5.30",
    ]);
  });

  it("names the day from the reader's today, in its time zone", () => {
    const format = new Formatter("en-GB", ZONE);
    const now = new Date("2026-12-17T22:30:00Z"); // 23:30 in Paris, still Thursday
    expect(
      [
        "2026-12-17T06:00:00Z",
        "2026-12-16T23:00:00Z", // midnight in Paris
        "2026-12-18T09:00:00Z",
        "2026-12-21T09:00:00Z",
        "2026-12-02T09:00:00Z",
        "2027-01-14T09:00:00Z",
      ].map((at) => format.day(at, now)),
    ).toEqual(["Today", "Today", "Tomorrow", "Monday", "Wed 02/12", "14/01/27"]);
    expect(format.day("2026-12-16T22:00:00Z", now)).toBe("Yesterday");
    expect(
      ["2026-12-02T09:00:00Z", "2026-12-31T23:30:00Z"].map((at) => format.monthDay(at, now)),
    ).toEqual(["02/12", "01/01/27"]);
    expect(format.ago("2026-12-17T22:28:00Z", now)).toBe("2 min ago");
    expect(format.ago("2026-12-17T19:00:00Z", now)).toBe("3 h ago");
  });

  it.each([
    ["en-US", "9 AM", "9 PM"],
    ["en-GB", "09:00", "21:00"],
  ])("labels the hours of a day as %s does", (locale, morning, evening) => {
    const format = new Formatter(locale, ZONE);
    expect([format.hour(9), format.hour(21)].map(plain)).toEqual([morning, evening]);
  });

  it.each([
    // 28/03/27, 02:00 becomes 03:00; 31/10/27, 03:00 becomes 02:00
    ["2027-03-28", 1.5, "2027-03-28T00:30:00.000Z"],
    ["2027-03-28", 9, "2027-03-28T07:00:00.000Z"],
    ["2027-10-31", 1.5, "2027-10-30T23:30:00.000Z"],
    ["2027-10-31", 9, "2027-10-31T08:00:00.000Z"],
  ])("finds the moment of a time on a day the clocks change: %s at %s", (day, hour, at) => {
    const format = new Formatter("en-GB", ZONE);
    expect(format.moment(day, hour * 60).toISOString()).toBe(at);
    expect(format.clock(at)).toBe(hour);
  });

  it.each([
    [ZONE, "2027-03-28", "2027-03-28T01:30:00.000Z"],
    ["America/New_York", "2027-03-14", "2027-03-14T07:30:00.000Z"],
  ])("takes 02:30 as 03:30 the day the clocks of %s skip it", (zone, day, at) => {
    const format = new Formatter("en-GB", zone);
    expect(format.moment(day, 150).toISOString()).toBe(at);
    expect(format.clock(at)).toBe(3.5);
  });

  it("gives a distance no more exactly than it is worth", () => {
    const format = new Formatter("en-GB", ZONE);
    expect([412, 980, 1430, 6000, 12_345].map((far) => plain(format.distance(far)))).toEqual([
      "400 m",
      "1 km",
      "1.4 km",
      "6 km",
      "12 km",
    ]);
  });

  it("follows the browser's language, or the region set in Settings", () => {
    vi.stubGlobal("navigator", { language: "fr-FR" });
    expect([formatLocale(null), formatLocale("US")]).toEqual(["fr-FR", "en-US"]);
  });

  it("finds a time by the clock of a trip: one that comes twice is the first, one jumped over is when you leave", () => {
    const leaves = Date.parse("2026-12-17T09:00:00Z");
    const to = (zone: string) => new Formatter("en-GB", ZONE, [{ at: leaves, zone }]);
    const at = (format: Formatter, minutes: number) =>
      format.moment("2026-12-17", minutes).toISOString().slice(11, 16);
    // 10:00 in Paris, 09:00 in Lisbon, 18:00 in Tokyo
    const [west, east] = [to("Europe/Lisbon"), to("Asia/Tokyo")];
    expect([at(west, 9.5 * 60), at(west, 11 * 60)]).toEqual(["08:30", "11:00"]);
    expect([at(east, 12 * 60), at(east, 19 * 60)]).toEqual(["09:00", "10:00"]);
  });
});
