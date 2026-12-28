// What Jess wrote, as one would say it (tech §6.5): no Markdown, no address, dates in words, and in parts short enough
// for any voice. The words go to the API as they are here, since only the app knows your formats.

import type { Formatter } from "@/lib/format";
import { plainText } from "@/lib/markdown";
import { type Writes, written } from "@/lib/markers";
import { sayDate } from "@/lib/say-date";

/** The most the API reads at once: PART_CHARACTERS (jess/commands/models/voices.py). */
export const PART_CHARACTERS = 300;
// The first is shorter, so the voice begins sooner
const FIRST_CHARACTERS = 120;

const ADDRESS = /<?\b(?:https?:\/\/|www\.)[^\s<>]*[^\s<>.,;:!?)\]}'"]>?/gi;
const ISO = /\b(\d{4}-\d{2}-\d{2})(?:T(\d{2}:\d{2})(?::\d{2})?)?\b/g;
const PICTOGRAM = /[\p{Extended_Pictographic}\u{FE0F}\u{200D}]/gu;
// A fence of code, a rule, or the line under a table's head
const NO_WORDS = /^\s*(?:(?:```|~~~).*|(?:[-*_]\s*){3,}|\|?[\s:|-]*-[\s:|-]*\|[\s:|-]*)$/;
// Of a heading, a quote or a list, one inside the other too
const LEAD = /^\s*(?:(?:#{1,6}|>|[-*+]|\d+[.)])\s+)+(?:\[[ xX]\]\s+)?/;
const ENDED = /[.!?…:;,。！？][)\]"'”»]*$/;
// Up to the end of a sentence: a full stop inside "11.40" isn't one
const SENTENCE = /.+?(?:[.!?…]+[)\]"'”»]*(?=\s|$)|[。！？]+|$)/gsu;

function lineWords(line: string): string {
  if (NO_WORDS.test(line)) return "";
  const text = line
    .replace(LEAD, "")
    .replace(/!\[/g, "[")
    .replace(/^\s*\||\|\s*$/g, "")
    .replace(/\s*\|\s*/g, ", ");
  const words = plainText(text)
    .replace(ADDRESS, "")
    .replace(PICTOGRAM, "")
    .replace(/~~/g, "")
    .replace(/\(\s*\)|\[\s*\]/g, "")
    .replace(/\s+/g, " ")
    .replace(/ (?=[.,;:!?)])/g, "")
    .trim();
  if (!/[\p{L}\p{N}]/u.test(words)) return "";
  // A pause between two lines
  return ENDED.test(words) ? words : `${words}.`;
}

/** The words of a text of Jess's, dates and amounts in your formats. Empty: there is nothing to say. */
export function spokenWords(format: Formatter, text: string): string {
  const says: Writes = {
    amount: (value, currency) => format.amount(value, currency),
    day: (at) => sayDate(format, at),
    when: (at) => `${sayDate(format, at)}, ${format.time(at)}`,
  };
  const words = text.split("\n").map(lineWords).filter(Boolean).join(" ");
  // A date the model didn't mark is said as one too
  return written(says, written(says, words).replace(ISO, marked));
}

const marked = (_: string, day: string, time?: string) =>
  time ? `{{time:${day}T${time}}}` : `{{date:${day}}}`;

/** A sentence too long for a part, cut after a comma if it has one, else between two words. */
function cut(sentence: string): string[] {
  const pieces: string[] = [];
  let left = sentence;
  while (left.length > PART_CHARACTERS) {
    const start = left.slice(0, PART_CHARACTERS);
    const comma = Math.max(start.lastIndexOf(", "), start.lastIndexOf("; ")) + 1;
    const at = comma || start.lastIndexOf(" ");
    // No space at all: never between the two halves of a character
    const hard = /[\uD800-\uDBFF]$/.test(start) ? PART_CHARACTERS - 1 : PART_CHARACTERS;
    const end = at > 0 ? at : hard;
    pieces.push(left.slice(0, end).trim());
    left = left.slice(end).trim();
  }
  return left ? [...pieces, left] : pieces;
}

/** The words in parts to be read one after the other, each of whole sentences where it can be. */
export function inParts(words: string): string[] {
  const sentences = (words.match(SENTENCE) ?? []).flatMap((each) => cut(each.trim()));
  const parts: string[] = [];
  for (const sentence of sentences) {
    const last = parts.at(-1);
    const most = parts.length === 1 ? FIRST_CHARACTERS : PART_CHARACTERS;
    if (last !== undefined && last.length + 1 + sentence.length <= most)
      parts[parts.length - 1] = `${last} ${sentence}`;
    else parts.push(sentence);
  }
  return parts;
}
