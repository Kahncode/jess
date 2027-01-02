// Where you write in a chat (daily-4-chats.js): what waits, with Remove; the field, whose button sends, or stops Jess
// or its work in the background, while nothing is typed; the chat's model, with its price, and what the chat cost.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useRef, useState } from "react";

import { api, ApiError, send } from "@/api/client";
import { JessBar } from "@/components/field";
import { Icon } from "@/components/icon";
import { usePhone } from "@/lib/phone";
import { useAssistant } from "@/lib/theme";
import { choicesQuery, idOf, modelsQuery, type Picked } from "@/routes/models/data";
import { modelWords } from "@/routes/models/words";
import { AddImport } from "@/routes/imports/add";
import { AddButton, MicButton } from "@/shell/adding/mic";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";
import { Attached } from "./attached";
import { type Attaching, pasted } from "./attaching";
import { type Chat, chatQuery, costOf, type Message, sortOut, usualModel } from "./data";
import { stoppedByField, useStopWork } from "./stop-work";

function useRefetch(chatId: string) {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: chatQuery(chatId).queryKey });
}

function Waiting({ chatId, message }: { chatId: string; message: Message }) {
  const { name } = useAssistant();
  const refetch = useRefetch(chatId);
  const say = useSay();
  const remove = () =>
    void send((init) =>
      api.DELETE("/api/chats/{chat_id}/messages/{message_id}", {
        params: { path: { chat_id: chatId, message_id: message.id } },
        ...init,
      }),
    )
      .catch((error: unknown) => {
        const read = error instanceof ApiError && error.code === "already_read";
        say(read ? "I already read this one." : "I couldn't remove it. Try again.");
      })
      .then(refetch);
  return (
    <div className="queued small">
      <span className="grow">
        {message.text}
        {message.pictures.length > 0 && <span className="muted"> · with a picture</span>}
        <br />
        <span className="muted">{name} reads this after the current step</span>
      </span>
      <button type="button" className="quiet" onClick={remove}>
        <Icon name="close" />
        Remove
      </button>
    </div>
  );
}

const MORE = "more";
const USUAL = "";

const idOrNone = (pick: Picked | null | undefined) => (pick ? idOf(pick) : USUAL);

/** The chat's own model, from the next reply on: the usual ones first, then all of them. */
function ModelPicker({ chat }: { chat: Chat }) {
  const format = useFormat();
  const say = useSay();
  const refetch = useRefetch(chat.id);
  const { data: models = [] } = useQuery(modelsQuery);
  const { data: choices } = useQuery(choicesQuery);
  const [all, setAll] = useState(false);
  const usable = models.filter(({ tools }) => tools);
  const usual = idOrNone(usualModel(choices));
  const own = idOrNone(chat.model);
  if (!usable.length) return null;
  const first = new Set([own, idOrNone(choices?.main[0]), idOrNone(choices?.cheap[0])]);
  const shown = usable.filter((each) => idOf(each) !== usual && (all || first.has(idOf(each))));
  const named = usable.find((each) => idOf(each) === usual);
  const pick = (value: string) => {
    if (value === MORE) {
      setAll(true);
      return;
    }
    const picked = usable.find((each) => idOf(each) === value);
    void send((init) =>
      api.PATCH("/api/chats/{chat_id}", {
        params: { path: { chat_id: chat.id } },
        body: { model: picked ? { place: picked.place, model: picked.model } : null },
        ...init,
      }),
    )
      .catch(() => {
        say("I couldn't change the model. Try again.");
      })
      .then(refetch);
  };
  return (
    <label>
      Model{" "}
      <select
        aria-label="Model for this chat"
        value={own === usual ? USUAL : own}
        onChange={(event) => {
          pick(event.target.value);
        }}
      >
        <option value={USUAL}>{named ? modelWords(format, named) : "The usual one"}</option>
        {shown.map((model) => (
          <option key={idOf(model)} value={idOf(model)}>
            {modelWords(format, model)}
          </option>
        ))}
        {!all && usable.length > shown.length + 1 && (
          <option value={MORE}>Another from the list</option>
        )}
      </select>
    </label>
  );
}

// A second press on Send, which has just become Stop, isn't a Stop
const ARMED_MS = 600;

export interface ComposerProps {
  /** null: what is written starts one. */
  chat: Chat | null;
  label: string;
  draft: string;
  onDraft: (text: string) => void;
  onSend: (text: string) => void;
  /** Files can be brought over here: only where the chat shows how that goes. */
  brings?: boolean | undefined;
  /** Bringing something over started a chat. */
  onStarted?: ((chatId: string) => void) | undefined;
  /** Without the model and the cost, beside a guide. */
  bare?: boolean | undefined;
  /** Pictures go with it, beside a guide. */
  attaching?: Attaching | undefined;
}

export function Composer(props: ComposerProps) {
  const { chat, label, draft, onDraft, onSend, brings, onStarted, bare, attaching } = props;
  const format = useFormat();
  const say = useSay();
  // In the place of the Jess bar, which has the + elsewhere
  const phone = usePhone();
  const sentAt = useRef(0);
  const queryClient = useQueryClient();
  const stopWork = useStopWork(chat?.id ?? "");
  const replying = chat?.replying ?? null;
  const empty = !draft.trim() && !attaching?.pictures.length;
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (empty) return;
    sentAt.current = Date.now();
    onSend(draft);
  };
  const stop = (runId: string) => {
    void send((init) =>
      api.POST("/api/runs/{run_id}/stop", { params: { path: { run_id: runId } }, ...init }),
    )
      .catch(() => {
        say("I couldn't stop. Try again.");
      })
      .then(() => queryClient.invalidateQueries({ queryKey: ["chat"] }));
  };
  const atWork = chat ? stoppedByField(chat) : undefined;
  const stops = empty && (replying !== null || atWork !== undefined);
  const onStop = () => {
    if (Date.now() - sentAt.current < ARMED_MS) return;
    if (replying !== null) stop(replying);
    else if (atWork) stopWork(atWork.id);
  };
  return (
    <div className="composer">
      {chat &&
        sortOut(chat).waiting.map((message) => (
          <Waiting key={message.id} chatId={chat.id} message={message} />
        ))}
      <div className="add-beside">
        <form onSubmit={submit}>
          <JessBar
            mic={
              bare ? undefined : (
                <MicButton inField chat={() => ({ chatId: chat?.id ?? null, itemIds: [] })} />
              )
            }
            label={label}
            value={draft}
            onChange={(event) => {
              onDraft(event.target.value);
            }}
            onStop={stops ? onStop : undefined}
            onPaste={attaching && pasted(attaching)}
          />
        </form>
        {phone && !bare && <AddButton />}
      </div>
      {attaching && <Attached {...attaching} />}
      {brings && !chat?.agent && <AddImport chatId={chat?.id ?? null} onStarted={onStarted} />}
      {chat && !bare && (
        <div className="under small muted">
          <ModelPicker chat={chat} />
          <span className="grow" />
          <span className="num" title="What this chat cost">
            {format.dollars(costOf(chat.messages))}
          </span>
        </div>
      )}
    </div>
  );
}
