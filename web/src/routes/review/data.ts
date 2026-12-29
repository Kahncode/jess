// The weekly review (features §10): the one that is open, or the last, read whole, and what settles it part by part.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, dataOf, type Schemas, send } from "@/api/client";
import { withKey } from "@/lib/api";
import { WHILE_RUNNING_MS } from "@/routes/week/plan/data";
import { liveQuery } from "@/shell/live";
import { type Call, useWrite } from "@/shell/undo-context";

export type Review = Schemas["WeeklyReviewView"];
export type Scored = Schemas["LastWeekObjective"];
export type How = Schemas["How"];
export type LooseEnd = Schemas["QuestionView"];
export type LooseEndAnswer = Schemas["LooseEndAnswer"];
export type Suggested = Schemas["Suggested"];

const KEY = ["review"] as const;

export const reviewQuery = {
  ...liveQuery({
    queryKey: KEY,
    queryFn: async () => dataOf(await api.GET("/api/reviews/latest")),
    tables: ["change_sets", "runs", "plan_runs", "chats", "blocks"],
  }),
  // In case the live stream stopped while it plans
  refetchInterval: (query: { state: { data: Review | null | undefined } }) =>
    query.state.data?.plan.run?.status === "running" ? WHILE_RUNNING_MS : (false as const),
};

/** What changes it: each says what it did, with Undo, and gives the review as it is then. */
export function useReviewWrites(id: string) {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const review = { review_id: id };
    const params = { path: review };
    const settle = async (call: Call<Schemas["Written_WeeklyReviewView_"]>) => {
      const { value } = await write(call);
      await queryClient.cancelQueries({ queryKey: KEY });
      queryClient.setQueryData(KEY, value);
    };
    return {
      /** Where you are, for when you come back on any device. Nothing you see waits for it. */
      stopAt: async (partId: string) => {
        await queryClient.cancelQueries({ queryKey: KEY });
        queryClient.setQueryData(
          KEY,
          (was: Review | null | undefined) => was && { ...was, at_part_id: partId },
        );
        await withKey((headers) =>
          api.PUT("/api/reviews/{review_id}/at", { params, body: { part_id: partId }, headers }),
        );
      },
      correct: (itemId: string, how: How) =>
        settle((init) =>
          api.PUT("/api/reviews/{review_id}/last-week/{item_id}", {
            params: { path: { ...review, item_id: itemId } },
            body: { how },
            ...init,
          }),
        ),
      answer: (questionId: string, body: LooseEndAnswer) =>
        settle((init) =>
          api.POST("/api/reviews/{review_id}/questions/{question_id}", {
            params: { path: { ...review, question_id: questionId } },
            body,
            ...init,
          }),
        ),
      keep: (kept: string[], left: string[]) =>
        settle((init) =>
          api.POST("/api/reviews/{review_id}/objectives", {
            params,
            body: { kept, left },
            ...init,
          }),
        ),
      plan: async () => {
        await send((init) => api.POST("/api/reviews/{review_id}/plan", { params, ...init }));
        await queryClient.invalidateQueries({ queryKey: KEY });
      },
      finish: () =>
        settle((init) => api.POST("/api/reviews/{review_id}/done", { params, ...init })),
    };
  }, [write, queryClient, id]);
}

export type ReviewWrites = ReturnType<typeof useReviewWrites>;
