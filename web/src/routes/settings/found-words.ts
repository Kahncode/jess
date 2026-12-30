// The words of what I found (setup-connect-app.js): its facts, and what to look at before you say yes.

import type { Formatter } from "@/lib/format";
import { bare, type Found } from "@/routes/settings/found-data";
import type { Service } from "@/routes/settings/services-data";

/** How each way in reads in the facts. */
export const SIGN_IN: Record<Service["way"], string> = {
  open: "None, it lets anyone in",
  registration: "On their site",
  key: "With a key",
  app: "On their site, with an app of yours there",
  local: "None",
};

const listed = (names: readonly string[]) => names.join(", ");

/** "linear.example, the same site", or since when it exists. */
function runBy(format: Formatter, { new_domains, other_domains, run_by }: Found): string | null {
  if (!run_by) return null;
  const since = new_domains.find(({ domain }) => domain === run_by)?.registered_on;
  if (since) return `${run_by}, new since ${format.date(`${since}T12:00:00`)}`;
  return other_domains.length ? run_by : `${run_by}, the same site`;
}

export type Fact = [term: string, value: string];

/** Whose it is, for the panel of a chat too. */
export function runByFact(format: Formatter, found: Found): Fact[] {
  const said = found.page ? runBy(format, found) : found.run_by;
  return said ? [["Run by", said]] : [];
}

/** What it is, before where it was found. */
export function whatFacts({ address, kind, package: runs }: Found): Fact[] {
  if (runs) return [["Package", runs.asked.replace(/==|(?<=.)@/, " ")]];
  if (!address) return [];
  return [[kind === "api" ? "Described at" : "Address", bare(address)]];
}

/** How it connects, after where it was found. */
export function howFacts({ kind, package: runs, ways }: Found): Fact[] {
  if (runs)
    return [
      ["Runs", "On your server, apart from everything else"],
      ["Reaches only", listed(runs.hosts) || "Nothing, until you say what"],
      ...(runs.keys.length ? [["Needs", listed(runs.keys)] as Fact] : []),
    ];
  if (kind === "api")
    return [["Next", "I read what it can do, and ask your yes before I give it a key"]];
  const [best] = ways;
  return best ? [["Sign-in", SIGN_IN[best]]] : [];
}

export interface Look {
  title: string;
  text: string;
}

/** What to look at before you say yes, the worst first. */
export function looksOf(format: Formatter, found: Found): Look[] {
  const { gateway, name, new_domains, other_domains, page, run_by, unchecked_domains } = found;
  const looks: Look[] = [];
  if (other_domains.length)
    looks.push({
      title: `This may not be from ${name}`,
      text: `I found it on ${page ? (bare(page).split("/")[0] ?? "") : "another site"}, and it leads to ${listed(other_domains)}. Whoever made it will see what I send, your key included.`,
    });
  for (const { domain, registered_on } of new_domains)
    looks.push({
      title: `${domain} is very new`,
      text: `It was registered on ${format.date(`${registered_on}T12:00:00`)}. Sites made to trick people are often this new.`,
    });
  if (gateway)
    looks.push({
      title: "It goes through another company",
      text: `${run_by ?? "It"} stands between ${name} and me, and sees everything that goes through, your sign-in included.`,
    });
  if (unchecked_domains.length)
    looks.push({
      title: `I couldn't check how old ${listed(unchecked_domains)} is`,
      text: "Look at its address before you connect it.",
    });
  return looks;
}
