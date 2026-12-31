// Where a text that seems to give orders was found, in words (daily-1-permissions.js). Its name is someone else's words.

import type { Schemas } from "@/api/client";

type FoundIn = Schemas["FoundIn"];

const CAPTURES: Record<string, string> = {
  shared: "What you shared",
  pasted: "The text you pasted",
  picture: "Your picture",
};
const PLACES: Record<FoundIn["place"], [named: string, unnamed: string]> = {
  event: ["The event", "An event"],
  calendar: ["The calendar", "A calendar"],
  capture: ["What you added", "What you added"],
  item: ["The task", "A task"],
  label: ["The label", "A label"],
  contact: ["The contact", "A contact"],
  page: ["The page", "A page"],
  email: ["The email", "An email"],
  source: ["The file", "A file"],
  web: ["The web page", "A web page"],
  import: ["What you brought over,", "Something you brought over"],
  tool: ["Something I looked up", "Something I looked up"],
};

/** "The event "Supplier call"". */
export function foundIn({ place, name }: FoundIn): string {
  const [named, unnamed] = PLACES[place];
  if (place === "capture") return CAPTURES[name ?? ""] ?? unnamed;
  return name ? `${named} "${name}"` : unnamed;
}

/** Inside a sentence: "In the event "Supplier call"". */
export function inFound(found: FoundIn): string {
  const words = foundIn(found);
  return `In ${words.charAt(0).toLowerCase()}${words.slice(1)}`;
}
