// Every change Automations makes: stop the one running, run now (or try it once), skip or move the next one, pause and resume one, remove a
// routine of yours or a reminder, pause and resume a space. Each goes through the undo line with Jess's summary and Undo; a try changes
// nothing of yours, so its line has no Undo. A refusal says why on the line. The list follows the live stream, and
// this tab refetches at once.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, send as sendIt } from "@/api/client";
import { type Call, useSay, useWrite, type Written } from "@/shell/undo-context";
import type { Automation } from "./data";
import { refusal } from "./words";

const routine = (name: string) => ({ params: { path: { name } } });
const condition = (id: string) => ({ params: { path: { condition_id: id } } });
const space = (id: string) => ({ params: { path: { space_id: id } } });

type Send = <T extends Written>(call: Call<T>) => Promise<void>;

function routineWrites(send: Send) {
  return {
    runNow: (name: string) =>
      send((init) =>
        api.POST("/api/automations/routines/{name}/run-now", { ...routine(name), ...init }),
      ),
    skipNext: (name: string) =>
      send((init) =>
        api.POST("/api/automations/routines/{name}/skip-next", { ...routine(name), ...init }),
      ),
    moveNext: (name: string, to: string) =>
      send((init) =>
        api.POST("/api/automations/routines/{name}/move-next", {
          ...routine(name),
          body: { to },
          ...init,
        }),
      ),
  };
}

function holdWrites(send: Send) {
  return {
    /** `until`: a day, YYYY-MM-DD; null: until resumed. A routine by its name, the others by their condition. */
    pause: (automation: Automation, until: string | null) => {
      const body = { until };
      if (automation.routine)
        return send((init) =>
          api.POST("/api/automations/routines/{name}/pause", {
            ...routine(automation.routine ?? ""),
            body,
            ...init,
          }),
        );
      return send((init) =>
        api.POST("/api/automations/conditions/{condition_id}/pause", {
          ...condition(automation.condition_id ?? ""),
          body,
          ...init,
        }),
      );
    },
    resume: (automation: Automation) => {
      if (automation.routine)
        return send((init) =>
          api.POST("/api/automations/routines/{name}/resume", {
            ...routine(automation.routine ?? ""),
            ...init,
          }),
        );
      return send((init) =>
        api.POST("/api/automations/conditions/{condition_id}/resume", {
          ...condition(automation.condition_id ?? ""),
          ...init,
        }),
      );
    },
    removeRoutine: (id: string) =>
      send((init) =>
        api.DELETE("/api/routines/{routine_id}", { params: { path: { routine_id: id } }, ...init }),
      ),
    removeReminder: (id: string) =>
      send((init) =>
        api.DELETE("/api/reminders/{reminder_id}", {
          params: { path: { reminder_id: id } },
          ...init,
        }),
      ),
  };
}

function spaceWrites(send: Send) {
  return {
    pauseSpace: (id: string, until: string | null) =>
      send((init) =>
        api.POST("/api/spaces/{space_id}/pause", { ...space(id), body: { until }, ...init }),
      ),
    resumeSpace: (id: string) =>
      send((init) => api.POST("/api/spaces/{space_id}/resume", { ...space(id), ...init })),
  };
}

export function useAutomationWrites() {
  const write = useWrite();
  const say = useSay();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const send: Send = async (call) => {
      try {
        const done = await write(call);
        // A try is only an entry in Activity: nothing to undo
        if (!done.change_set_id && done.summary) say(done.summary);
      } catch (error) {
        say(refusal(error));
      }
      for (const key of ["automations", "spaces", "routines"])
        void queryClient.invalidateQueries({ queryKey: [key] });
    };
    const stop = async (runId: string) => {
      const params = { path: { run_id: runId } };
      try {
        const { status } = await sendIt((init) =>
          api.POST("/api/runs/{run_id}/stop", { params, ...init }),
        );
        say(status === "stopped" ? "Stopped" : "It had ended already");
      } catch (error) {
        say(refusal(error));
      }
      void queryClient.invalidateQueries({ queryKey: ["automations"] });
    };
    return { stop, ...routineWrites(send), ...holdWrites(send), ...spaceWrites(send) };
  }, [write, say, queryClient]);
}

export type AutomationWrites = ReturnType<typeof useAutomationWrites>;
