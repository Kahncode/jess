// The Jess bar, on every screen (features §9b): what you ask starts a chat, on the task or project on screen, and opens
// it. In the header on a computer, over the tabs on a phone.

import { useRouter } from "@tanstack/react-router";
import { type SubmitEvent, useState } from "react";

import { JessBar } from "@/components/field";
import { useAssistant } from "@/lib/theme";
import { AddButton, MicButton } from "@/shell/adding/mic";
import { useChats } from "@/shell/chats-context";
import { useSay } from "@/shell/undo-context";

export function AskBar() {
  const { name } = useAssistant();
  const router = useRouter();
  const { say, onScreen } = useChats();
  const line = useSay();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const ask = async () => {
    const itemId = onScreen();
    setSending(true);
    const said = await say({ chatId: null, itemIds: itemId ? [itemId] : [] }, text);
    setSending(false);
    if ("refused" in said) {
      line(said.refused);
      return;
    }
    setText("");
    // Held back: the new chat says why, and what to do
    const open = "held" in said ? "new" : said.chatId;
    void router.navigate({ to: "/chats", search: { open } });
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (text.trim() && !sending) void ask();
  };
  return (
    <div className="jess-bar">
      <form className="contents" onSubmit={submit}>
        <JessBar
          mic={
            <MicButton
              inField
              chat={() => {
                const itemId = onScreen();
                return { chatId: null, itemIds: itemId ? [itemId] : [] };
              }}
            />
          }
          label={`Ask ${name}`}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
          }}
        />
      </form>
      <AddButton />
    </div>
  );
}
