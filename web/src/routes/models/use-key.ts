// OpenRouter's key: saved in the vault, then tested, which brings the models. The vault keeps a key whose account has no
// credit, so checking it again asks for nothing more; a key OpenRouter doesn't know is typed again.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, send, type Schemas } from "@/api/client";
import type { Results } from "@/guides/guide";
import { type OpenRouterCheck, type OpenRouterProblem, resultsOf } from "@/guides/openrouter";
import { saveValue } from "@/lib/secure-field";
import { isWaiting, REFUSED, type Secret, secretsQuery } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";

const PLACE: Schemas["Place"] = "openrouter";
const AT = { params: { path: { place: PLACE } } };
const WORKS: Results<OpenRouterCheck, OpenRouterProblem> = { key: null, credit: null };

/** Save it in the vault, in place of the one there is. */
export const saveModelsKey = (key: string) =>
  saveValue((init) => api.POST("/api/models/places/{place}/fields", { ...AT, ...init }), key);

/** Try the one in the vault. Throws an ApiError when it doesn't work. */
export const testModelsKey = () =>
  send((init) => api.POST("/api/models/places/{place}/test", { ...AT, ...init }));

export interface ModelsKey {
  /** The key in the vault, unless another is being typed in its place. */
  saved: Secret | undefined;
  /** What the last test found here. */
  results: Results<OpenRouterCheck, OpenRouterProblem> | null;
  refused: string;
  busy: boolean;
  /** Type another in its place. */
  replace: () => void;
  /** Save the key typed, if any, then test the one there is. */
  check: (typed: string | undefined, clear: () => void) => Promise<void>;
}

export function useModelsKey(): ModelsKey {
  const queryClient = useQueryClient();
  const { data: secrets = [] } = useQuery(secretsQuery);
  const [replacing, setReplacing] = useState(false);
  const [results, setResults] = useState<ModelsKey["results"]>(null);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const held = secrets.find((each) => each.connection === PLACE && !isWaiting(each));

  const check: ModelsKey["check"] = async (typed, clear) => {
    setBusy(true);
    setRefused("");
    setResults(null);
    try {
      if (typed) {
        await saveModelsKey(typed);
        clear();
        setReplacing(false);
      }
      await testModelsKey();
      setResults(WORKS);
    } catch (error) {
      const found = error instanceof ApiError ? resultsOf(error.code) : null;
      if (found) setResults(found);
      else setRefused(refusalText(error, REFUSED));
      if (found?.key === "key_refused") setReplacing(true);
    } finally {
      // Saved or not: the vault may have it though its answer was lost
      await queryClient.invalidateQueries({ queryKey: secretsQuery.queryKey });
      await queryClient.invalidateQueries({ queryKey: ["models"] });
      setBusy(false);
    }
  };
  const replace = () => {
    setReplacing(true);
    setResults(null);
  };
  return { saved: replacing ? undefined : held, results, refused, busy, replace, check };
}
