// Beside the brain dump (setup-onboarding-2.js): what you have somewhere else comes over in a chat of its own, while the
// setup goes on. It counts as your dump: the setup is then at the next step.

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { onboardingQuery } from "@/routes/setup/progress";
import { useStep } from "@/routes/setup/step";
import { useChats } from "@/shell/chats-context";
import { useWrite } from "@/shell/undo-context";

const ASKED = "I want to bring over what I have somewhere else.";

export function BringItOver({ before }: { before: () => Promise<void> }) {
  const { step } = useStep();
  const { say } = useChats();
  const router = useRouter();
  const write = useWrite();
  const queryClient = useQueryClient();
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const bring = async () => {
    await before();
    const said = await say({ chatId: null }, ASKED);
    if (!("chatId" in said)) throw new Error("No chat");
    const { value } = await write((init) =>
      api.POST("/api/onboarding/confirm", { body: { key: step.id }, ...init }),
    );
    queryClient.setQueryData(onboardingQuery.queryKey, value);
    await router.navigate({ to: "/chats", search: { open: said.chatId } });
  };
  return (
    <>
      <div className="flex flex-wrap items-center gap-4">
        <span className="min-w-0 basis-60 flex-1">
          You have it somewhere else already?
          <br />
          <span className="small muted">
            Another assistant, a task app, a folder of notes. You go on here, and it comes to your
            Inbox in parts
          </span>
        </span>
        <Button
          action="choose-file"
          aria-disabled={busy}
          onClick={() => {
            if (busy) return;
            setBusy(true);
            setRefused("");
            bring().catch(() => {
              setRefused("I couldn't open a chat for it. Try again.");
              setBusy(false);
            });
          }}
        >
          Bring it over
        </Button>
      </div>
      {refused && <Warning>{refused}</Warning>}
    </>
  );
}
