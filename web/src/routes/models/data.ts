// The models (tech §4.3, D100, D212): the lists of the places they come from, with their prices, the main and the cheap
// ones you picked, and the jobs with their own. The screens show and change the first of each list.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

export type Model = Schemas["ModelView"];
/** A model as it is picked: by its place, and its name there. */
export type Picked = Schemas["Pick"];
export type Choices = Schemas["ChoicesView"];
export type JobModel = Schemas["RoleView"];
export type SpeechModel = Schemas["SpeechModelView"];
export type EmbeddingModel = Schemas["EmbeddingModelView"];
export type VoiceModel = Schemas["VoiceModelView"];
/** The two you pick; speech follows the cheapest that does it, brain search and reading aloud none. */
export type Slot = Exclude<JobModel["follows"], "cheapest_speech" | null>;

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

/** Those that find text by its meaning, the cheapest first. */
export const embeddingsQuery = liveQuery({
  queryKey: ["models", "embeddings"],
  queryFn: async () => dataOf(await api.GET("/api/models/embeddings")),
  tables: ["embedding_models"],
});

/** Those that read aloud, the cheapest first. */
export const voicesQuery = liveQuery({
  queryKey: ["models", "voices"],
  queryFn: async () => dataOf(await api.GET("/api/models/voices")),
  tables: ["voice_models"],
});

export const choicesQuery = liveQuery({
  queryKey: ["models", "choices"],
  queryFn: async () => dataOf(await api.GET("/api/models/roles")),
  tables: ["model_choices", "model_prices", "speech_models", "embedding_models", "voice_models"],
});

/** One id for both: two places may list a model of the same name. */
export const idOf = ({ place, model }: Picked) => `${place}/${model}`;

/** A model of OpenRouter's, the one place for speech, brain search and reading aloud. */
export const atOpenRouter = (model: string): Picked => ({ place: "openrouter", model });

/** Both picked: what the onboarding's step asks for. */
export const isPicked = (choices: Choices) => choices.main.length > 0 && choices.cheap.length > 0;

export function useModelWrites() {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const shown = (written: Schemas["Written_ChoicesView_"]) => {
      queryClient.setQueryData(choicesQuery.queryKey, written.value);
    };
    return {
      pick: async (slot: Slot, model: Picked) => {
        shown(
          await write((init) =>
            api.PATCH("/api/models/roles", { body: { [slot]: model }, ...init }),
          ),
        );
      },
      /** A job's own model; null: the one it follows again, if any. `voice`: to read aloud, one of the model's. */
      setJob: async (role: JobModel["role"], model: Picked | null, voice?: string) => {
        shown(
          await write((init) =>
            api.PUT("/api/models/roles/{role}", {
              params: { path: { role } },
              body: { model, ...(voice && { voice }) },
              ...init,
            }),
          ),
        );
      },
    };
  }, [write, queryClient]);
}
