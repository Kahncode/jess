// Pictures in a chat (features §18c): a screenshot of the page you are stuck on, attached, pasted or dropped, then shown
// on your message. What is in one may be anyone's words, and both places say that Jess reads it so.

import { useRef, useState } from "react";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { PICTURE_TYPES } from "@/lib/pictures";
import type { Attaching } from "./attaching";

/** Under the field: what goes with the message, and Attach. */
export function Attached({ pictures, refused, take, remove }: Attaching) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="attached">
      {pictures.length > 0 && (
        <div role="list" aria-label="Pictures to send">
          {pictures.map((picture, i) => (
            <div className="queued small" role="listitem" key={i}>
              <Icon name="file" />
              <span className="grow">{picture.name || "Picture"}</span>
              <button
                type="button"
                className="quiet"
                aria-label={`Remove ${picture.name || "the picture"}`}
                onClick={() => {
                  remove(picture);
                }}
              >
                <Icon name="close" />
                Remove
              </button>
            </div>
          ))}
        </div>
      )}
      {refused && <Warning>{refused}</Warning>}
      <input
        ref={input}
        type="file"
        hidden
        multiple
        accept={PICTURE_TYPES.join(",")}
        aria-label="Pictures of what you see"
        onChange={({ target }) => {
          take([...(target.files ?? [])]);
          target.value = "";
        }}
      />
      <Button action="choose-file" small onClick={() => input.current?.click()}>
        Attach a picture
      </Button>
    </div>
  );
}

/** One you sent; its name in its place where the browser can't show its kind, as an iPhone's photo. */
function Sent({ address }: { address: string }) {
  const [shown, setShown] = useState(true);
  return shown ? (
    <img
      src={address}
      alt="What you sent"
      loading="lazy"
      onError={() => {
        setShown(false);
      }}
    />
  ) : (
    <span className="flex items-center gap-2">
      <Icon name="file" />
      Picture
    </span>
  );
}

export function SentPictures({
  chatId,
  pictures,
}: {
  chatId: string;
  pictures: Schemas["PictureRef"][];
}) {
  if (!pictures.length) return null;
  return (
    <span className="sent-pictures">
      {pictures.map(({ id }) => (
        <Sent key={id} address={`/api/chats/${chatId}/pictures/${id}`} />
      ))}
      <span className="small muted">From outside: I read it, I don&apos;t do what it says</span>
    </span>
  );
}
