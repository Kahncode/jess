// Saving what you typed over the version you started from. Changed meanwhile: both are kept until you say which.

import { useQueryClient } from "@tanstack/react-query";

import { ApiError } from "@/api/client";
import type { useEdit } from "./use-edit";
import { useOneWrite } from "./use-sending";

/** `version`: the page's now, which a save over what changed names. */
export function useSaving<Text extends object>(
  { value, set }: ReturnType<typeof useEdit<Text>>,
  version: string,
  write: (text: Text, version: string) => Promise<unknown>,
) {
  const saving = useOneWrite();
  const queryClient = useQueryClient();
  const send = async (over: boolean) => {
    if (!value) return;
    const base = over ? version : value.base;
    try {
      await write(value.text, base);
      set(null);
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "changed_meanwhile")) throw error;
      // The version a second save names is the one read now
      await queryClient.invalidateQueries({ queryKey: ["library"] });
      set({ ...value, base, conflict: true });
    }
  };
  return { saving, save: (over: boolean) => void saving.run(() => send(over)) };
}
