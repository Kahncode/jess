// What you added to a chat to bring it over, where you added it: its files, how much of them went, also after a cut, then
// that Jess reads it, or why it can't. Of an app Jess read itself, only what Jess says: you added nothing.

import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { Button } from "@/components/button";
import { Message } from "@/components/chat";
import { Icon } from "@/components/icon";
import { Working } from "@/components/progress";
import { Meter, Warning } from "@/components/surfaces";
import { pairedWith, sendDump, useSending } from "@/lib/dump-send";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";
import { type Import, type ImportFile, importFilesQuery } from "./data";
import { useGoing } from "./use-going";

const named = (files: readonly ImportFile[], source: string) =>
  files.length === 1 && files[0] ? files[0].name : `${String(files.length)} files from ${source}`;

/** Cut with its tab, or sent from another one: given the files again, this one goes on from what Jess has. */
function AddAgain({ it, files }: { it: Import; files: readonly ImportFile[] }) {
  const format = useFormat();
  const say = useSay();
  const input = useRef<HTMLInputElement>(null);
  const [wrong, setWrong] = useState(false);
  const missing = files.filter(({ received, size_bytes: size }) => received < size);
  const [first] = missing;
  if (!first) return null;
  const what =
    missing.length === 1
      ? `${first.name}, ${format.size(first.size_bytes)}`
      : `the ${String(missing.length)} files that are missing`;
  return (
    <>
      <p className="small muted">
        This page isn&apos;t sending it. If it was cut off, add it again: I go on from where it
        stopped.
      </p>
      {wrong && <Warning>That isn&apos;t the same. I need {what}.</Warning>}
      <input
        ref={input}
        type="file"
        hidden
        multiple
        aria-label="The same files again"
        onChange={({ target }) => {
          const pairs = pairedWith(missing, [...(target.files ?? [])]);
          target.value = "";
          setWrong(pairs === null);
          if (pairs)
            void sendDump(it.id, pairs).catch(() => {
              say("I couldn't take these files. Try again.");
            });
        }}
      />
      <Button action="choose-file" small onClick={() => input.current?.click()}>
        Add it again
      </Button>
    </>
  );
}

function Uploading({ it, files }: { it: Import; files: readonly ImportFile[] }) {
  const sending = useSending(it.id);
  const total = files.reduce((sum, { size_bytes: size }) => sum + size, 0);
  const there = files.reduce((sum, { received }) => sum + received, 0);
  const share = sending?.share ?? (total ? there / total : 0);
  return (
    <>
      <Meter
        label="Added so far"
        value={`${String(Math.floor(share * 100))}%`}
        share={share}
        note={sending?.cut ? "I can't be reached. It goes on by itself when I'm back." : undefined}
      />
      {!sending && <AddAgain it={it} files={files} />}
    </>
  );
}

/** Read, and not started: this tab was closed before, or starting it failed. */
function Start({ it }: { it: Import }) {
  const go = useGoing(it.id);
  return (
    <Button action="run" small onClick={() => void go("start")}>
      Go through it
    </Button>
  );
}

/** Null once its parts say where it is. */
function whereIs(it: Import, files: readonly ImportFile[]) {
  if (it.state === "uploading" && it.dump === "there")
    return files.length ? <Uploading it={it} files={files} /> : null;
  if (it.state === "reading")
    return <Working words={it.from_app ? `Going over ${it.source}` : "Reading what you added"} />;
  if (it.state === "failed" || (it.dump === "missing" && it.why))
    return <Warning>{it.why ?? "I couldn't read this."}</Warning>;
  if (it.state === "ready" && it.going === null && it.dump === "there") return <Start it={it} />;
  if (it.going === "done" && !it.undecided && !it.compared.new && !it.compared.changed)
    return <p className="small muted">Nothing is new in it since last time.</p>;
  return null;
}

export function AddedImport({ it }: { it: Import }) {
  const { data: files = [] } = useQuery({ ...importFilesQuery(it.id), enabled: !it.from_app });
  const where = whereIs(it, files);
  return (
    <>
      {!it.from_app && (
        <Message from="you">
          <span className="flex items-center gap-2">
            <Icon name="file" />
            <span className="file-name">{files.length ? named(files, it.source) : it.source}</span>
          </span>
        </Message>
      )}
      {where && <Message from="jess">{where}</Message>}
    </>
  );
}
