// What a model is picked from: the list of its kind, each with its price in words.

import { useQuery } from "@tanstack/react-query";

import { useFormat } from "@/shell/format";
import {
  atOpenRouter,
  embeddingsQuery,
  idOf,
  modelsQuery,
  type Picked,
  speechQuery,
  voicesQuery,
} from "./data";
import { briefWords, hourWords, priceWords, readWords } from "./words";

/** What a list of the picker offers: a model, or a voice. */
export interface Choice {
  id: string;
  name: string;
  /** What is searched beside its name: what its provider calls it. */
  called: string;
  /** Its price, in words: a voice has none. */
  price?: string;
}

export interface Offered extends Choice {
  pick: Picked;
  /** Whether it can call Jess's functions. */
  tools: boolean;
  /** Of one that reads aloud: its voices. */
  voices?: string[];
}

/** What a model gives: text, a recording's words, what a text means, or a voice. The provider lists each apart. */
export type Kind = "text" | "speech" | "embeddings" | "voice";

const offer = (pick: Picked, name: string, price: string, tools = false): Offered => ({
  id: idOf(pick),
  pick,
  name,
  called: pick.model,
  price,
  tools,
});

/** The list of a kind; undefined until it is here. */
export function useOffered(kind: Kind): Offered[] | undefined {
  const format = useFormat();
  const { data: models } = useQuery({ ...modelsQuery, enabled: kind === "text" });
  const { data: speaking } = useQuery({ ...speechQuery, enabled: kind === "speech" });
  const { data: finding } = useQuery({ ...embeddingsQuery, enabled: kind === "embeddings" });
  const { data: reading } = useQuery({ ...voicesQuery, enabled: kind === "voice" });
  switch (kind) {
    case "text":
      return models?.map((each) => {
        const { place, model, name, tools } = each;
        return offer({ place, model }, name, priceWords(format, each), tools);
      });
    case "speech":
      return speaking?.map((each) =>
        offer(atOpenRouter(each.model), each.name, hourWords(format, each)),
      );
    case "embeddings":
      return finding?.map((each) =>
        offer(atOpenRouter(each.model), each.name, readWords(format, each)),
      );
    case "voice":
      return reading?.map((each) => ({
        ...offer(atOpenRouter(each.model), each.name, briefWords(format, each)),
        voices: each.voices,
      }));
  }
}
