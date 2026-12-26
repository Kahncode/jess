// Recordings that wait, and what is done with one: try again, delete it, or say it in its chat.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useCallback } from "react";

import { api, send } from "@/api/client";
import { forgetKept, type KeptRecording } from "@/lib/captures-kept";
import { useAdding } from "@/shell/adding/context";
import { type Capture, capturesQuery } from "@/shell/adding/queries";
import { useChats } from "@/shell/chats-context";
import { useSay } from "@/shell/undo-context";

export interface WaitingNote {
  id: string;
  at: number | string;
  /** On the device, when it is. */
  here?: KeptRecording;
  /** At Jess's, when it is. */
  there?: Capture;
}

const stuck = ({ state }: Capture) => state === "failed" || state === "to_read";

/** Recordings that wait for the network, for Jess or for you, the oldest first. */
export function useWaitingNotes(): WaitingNote[] {
  const { kept } = useAdding();
  const { data: captures = [] } = useQuery(capturesQuery);
  const notes: WaitingNote[] = [];
  for (const here of kept) {
    if (here.kind !== "recording") continue;
    const there = captures.find(({ id }) => id === here.id);
    // Jess has it, and is writing it down
    if (here.state === "sent" && !(there && stuck(there))) continue;
    notes.push({ id: here.id, at: here.at, here, ...(there && { there }) });
  }
  for (const there of captures)
    if (stuck(there) && !notes.some(({ id }) => id === there.id))
      notes.push({ id: there.id, at: there.created_at, there });
  return notes.sort((a, b) => (a.id < b.id ? -1 : 1));
}

/** Try one again that Jess has but couldn't read or sort. */
export function useTryNow() {
  const say = useSay();
  return (id: string) => {
    const params = { path: { capture_id: id } };
    void send((init) => api.POST("/api/captures/{capture_id}/try", { params, ...init })).catch(
      () => {
        say("I couldn't try again. Try in a moment.");
      },
    );
  };
}

/** Delete a recording, here and at Jess's. */
export function useDeleteNote() {
  const { forget } = useAdding();
  const queryClient = useQueryClient();
  const say = useSay();
  return (id: string, there: boolean) => {
    if (!there) {
      forget(id);
      return;
    }
    const params = { path: { capture_id: id } };
    void send((init) => api.DELETE("/api/captures/{capture_id}", { params, ...init })).then(
      () => {
        forget(id);
        void queryClient.invalidateQueries({ queryKey: ["captures"] });
      },
      () => {
        say("I couldn't delete this. Try again.");
      },
    );
  };
}

/** Say the text of a recording in its chat, once, then forget the recording. Resolves with why it couldn't. */
export function useSayNote() {
  const { say } = useChats();
  const router = useRouter();
  const line = useSay();
  return useCallback(
    async ({ id, chat }: KeptRecording, text: string): Promise<string | null> => {
      if (!chat) return null;
      const from = router.state.location.href;
      const said = await say({ chatId: chat.chatId, itemIds: chat.itemIds }, text, false, chat.key);
      if ("refused" in said) return said.refused;
      const params = { path: { capture_id: id } };
      await send((init) => api.DELETE("/api/captures/{capture_id}", { params, ...init })).catch(
        () => undefined,
      );
      await forgetKept(id);
      // You went on to something else meanwhile: it doesn't take you away from it
      if (router.state.location.href === from) {
        const open = "held" in said ? (chat.chatId ?? "new") : said.chatId;
        void router.navigate({ to: "/chats", search: { open } });
      } else line("What you said is in your chats");
      return null;
    },
    [line, router, say],
  );
}
