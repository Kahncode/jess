// The models (tech §4.3, D100): OpenRouter's list with its prices, the main and the cheap one you picked, and the jobs
// with one of their own.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

export type Model = Schemas["ModelView"];
export type Choices = Schemas["ChoicesView"];
export type JobModel = Schemas["RoleView"];
export type SpeechModel = Schemas["SpeechModelView"];
/** The two you pick; speech follows the cheapest that does it. */
export type Slot = Exclude<JobModel["follows"], "cheapest_speech">;

/** Empty until the key was tested. */
export const modelsQuery = liveQuery({
  queryKey: ["models", "list"],
  queryFn: async () => dataOf(await api.GET("/api/models")),
  tables: ["model_prices"],
});

/** Those that turn speech into text, the cheapest first. */
export const speechQuery = liveQuery({
  queryKey: ["models", "speech"],
  queryFn: async () => dataOf(await api.GET("/api/models/speech")),
  tables: ["speech_models"],
});

export const choicesQuery = liveQuery({
  queryKey: ["models", "choices"],
  queryFn: async () => dataOf(await api.GET("/api/models/roles")),
  tables: ["model_choices", "model_prices", "speech_models"],
});

/** Both picked: what the onboarding's step asks for. */
export const isPicked = (choices: Choices) => Boolean(choices.main && choices.cheap);

export function useModelWrites() {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const shown = (written: Schemas["Written_ChoicesView_"]) => {
      queryClient.setQueryData(choicesQuery.queryKey, written.value);
    };
    return {
      pick: async (slot: Slot, model: string) => {
        shown(
          await write((init) =>
            api.PATCH("/api/models/roles", { body: { [slot]: model }, ...init }),
          ),
        );
      },
      /** A job's own model; null: the one it follows again. */
      setJob: async (role: JobModel["role"], model: string | null) => {
        shown(
          await write((init) =>
            api.PUT("/api/models/roles/{role}", {
              params: { path: { role } },
              body: { model },
              ...init,
            }),
          ),
        );
      },
    };
  }, [write, queryClient]);
}
