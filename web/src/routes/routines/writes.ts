// Every change of a routine, each on the undo line. A change is a function of the routine as it is now, and they are sent
// one after the other, so two quick presses never undo each other.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, send, type Schemas } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { type Call, useWrite, type Written } from "@/shell/undo-context";
import { type OwnPart, type RoutineSpec, routinesQuery, slowBurnQuery, specOf } from "./data";

const REFUSED: Record<string, string> = {
  page_not_found: "That page isn't in the brain any more. Pick another one.",
  bad_path: "Your core facts can't be used for this. Pick another page.",
  no_place_marked:
    "That template has no part marked for me. In it, put <!-- jess: a name --> above and <!-- /jess --> below where I may write.",
};

/** Why a change was refused, as said. */
export const refusal = (error: unknown) => refusalText(error, REFUSED);

type Written_ = Schemas["Written_RoutineView_"];

let last: Promise<unknown> = Promise.resolve();

/** After the change before it, whether that one went through or not. */
function inTurn<T>(run: () => Promise<T>): Promise<T> {
  const next = last.then(run, run);
  last = next.catch(() => null);
  return next;
}

export function useRoutineWrites() {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const sent = async <T extends Written>(call: Call<T>, ...keys: string[]) => {
      const written = await write(call);
      await Promise.all(
        keys.map((key) => queryClient.invalidateQueries({ queryKey: [key], exact: false })),
      );
      return written;
    };
    return {
      /** Throws the API's refusal, as each of these. */
      change: (id: string, how: (now: RoutineSpec) => RoutineSpec) =>
        inTurn(async () => {
          const routines = await queryClient.query({ ...routinesQuery, staleTime: 0 });
          const now = routines.find((routine) => routine.id === id);
          if (!now) throw new Error("The routine is gone");
          const params = { path: { routine_id: id } };
          const body = how(specOf(now));
          await sent<Written_>(
            (init) => api.PUT("/api/routines/{routine_id}", { params, body, ...init }),
            "routines",
            "automations",
          );
        }),
      add: async (body: RoutineSpec) => {
        const { value } = await sent<Written_>(
          (init) => api.POST("/api/routines", { body, ...init }),
          "routines",
          "automations",
        );
        return value;
      },
      /** Nothing of yours changes, so there is nothing to undo. */
      tryPart: (body: OwnPart) =>
        send((init) => api.POST("/api/routines/parts/try", { body, ...init })),
      turnSlowBurn: async (spaceId: string, on: boolean) => {
        const params = { path: { space_id: spaceId } };
        await sent(
          (init) => api.PUT("/api/slow-burn/spaces/{space_id}", { params, body: { on }, ...init }),
          slowBurnQuery.queryKey[0] ?? "",
        );
      },
    };
  }, [write, queryClient]);
}

export type RoutineWrites = ReturnType<typeof useRoutineWrites>;
