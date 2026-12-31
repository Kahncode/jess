// "Talk about it", under every card of the Inbox (features §9b): its chat opens with the card in it, and calls no model
// until you write.

import { useRouter } from "@tanstack/react-router";
import { useRef } from "react";

import { api, ApiError, send } from "@/api/client";
import { Button } from "@/components/button";
import type { Card } from "@/routes/inbox/data";
import { useShortcut, useShortcutKey } from "@/shell/shortcut-registry";
import { useSay } from "@/shell/undo-context";

export function TalkAboutIt({ card }: { card: Card }) {
  const router = useRouter();
  const say = useSay();
  const key = useShortcutKey("talk");
  const opening = useRef(false);
  const open = async () => {
    if (opening.current) return;
    opening.current = true;
    try {
      const params = { path: { decision_id: card.id } };
      const { chat_id } = await send((init) =>
        api.POST("/api/decisions/{decision_id}/chat", { params, ...init }),
      );
      await router.navigate({ to: "/chats", search: { open: chat_id } });
    } catch (error) {
      const closed = error instanceof ApiError && error.status === 409;
      say(
        closed ? "This card is closed already." : "I couldn't open a chat about this. Try again.",
      );
    } finally {
      opening.current = false;
    }
  };
  useShortcut("talk", () => void open());
  return (
    <div>
      <Button action="talk" onClick={() => void open()}>
        Talk about it
        {key && <kbd>{key}</kbd>}
      </Button>
    </div>
  );
}
