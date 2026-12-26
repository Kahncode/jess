// The panel of the + (daily-5-capture.js): beside the Jess bar on a computer, a sheet right above the keyboard on a
// phone. Escape closes it, and what is typed is still there the next time; it never stops a recording.

import { type DragEvent, useEffect, useEffectEvent, useRef } from "react";

import { Button } from "@/components/button";
import { usePhone } from "@/lib/phone";
import { useAdding, type View } from "@/shell/adding/context";
import { usePictures } from "@/shell/adding/pictures";
import { ReadingView } from "@/shell/adding/reading";
import { BlockedView, HoldingView, RecordingView } from "@/shell/adding/recording";
import { Typing } from "@/shell/adding/typing";
import { WaitingView } from "@/shell/adding/waiting";

/** Keeps the sheet above the phone's keyboard, which covers the page's end without telling the page. */
function useAboveKeyboard(phone: boolean) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const visible = window.visualViewport;
    const sheet = ref.current;
    if (!phone || !visible || !sheet) return;
    const place = () => {
      const under = Math.max(0, window.innerHeight - visible.height - visible.offsetTop);
      sheet.style.bottom = `${String(under)}px`;
      sheet.style.maxHeight = `${String(visible.height)}px`;
    };
    place();
    visible.addEventListener("resize", place);
    visible.addEventListener("scroll", place);
    return () => {
      visible.removeEventListener("resize", place);
      visible.removeEventListener("scroll", place);
    };
  }, [phone]);
  return ref;
}

/** Whether leaving it would stop nothing: a recording under way ends only with its own buttons. */
const closes = (view: View) => view.name !== "recording" && view.name !== "holding";

/** Whether a press is in the panel or on the +, which closes it by itself. */
function isInside(event: Event, panel: HTMLElement | null) {
  const target = event.target as Element;
  // What was pressed may be gone already, as an option picked
  return (
    !target.isConnected ||
    panel?.contains(target) === true ||
    target.closest(".add-button") !== null
  );
}

/** Escape anywhere, or a press outside it. */
function useClosing(view: View, panel: { current: HTMLElement | null }) {
  const { show } = useAdding();
  const close = useEffectEvent((event: Event) => {
    if (event.defaultPrevented || !closes(view)) return;
    if (event instanceof KeyboardEvent ? event.key !== "Escape" : isInside(event, panel.current))
      return;
    show(null);
  });
  useEffect(() => {
    const listener = (event: Event) => {
      close(event);
    };
    document.addEventListener("keydown", listener);
    document.addEventListener("pointerdown", listener);
    return () => {
      document.removeEventListener("keydown", listener);
      document.removeEventListener("pointerdown", listener);
    };
  }, []);
}

function Body({ view, pictures }: { view: View; pictures: ReturnType<typeof usePictures> }) {
  switch (view.name) {
    case "typing":
      return <Typing pictures={pictures} />;
    case "recording":
      return <RecordingView />;
    case "holding":
      return <HoldingView />;
    case "blocked":
      return <BlockedView problem={view.problem} />;
    case "reading":
      return <ReadingView key={view.id} id={view.id} />;
    case "waiting":
      return <WaitingView />;
  }
}

function Panel({ view }: { view: View }) {
  const { show } = useAdding();
  const phone = usePhone();
  const ref = useAboveKeyboard(phone);
  const pictures = usePictures();
  useClosing(view, ref);
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    const files = [...event.dataTransfer.files];
    if (!files.length) return;
    show({ name: "typing" });
    pictures.take(files);
  };
  return (
    <section
      ref={ref}
      role="dialog"
      aria-label="Add"
      className="add-panel"
      data-view={view.name}
      onDragOver={(event) => {
        if (closes(view)) event.preventDefault();
      }}
      onDrop={closes(view) ? onDrop : undefined}
    >
      {closes(view) && (
        <div className="add-close">
          <Button
            action="close"
            small
            square
            aria-label="Close"
            onClick={() => {
              show(null);
            }}
          />
        </div>
      )}
      <Body view={view} pictures={pictures} />
    </section>
  );
}

export function AddPanel() {
  const { view } = useAdding();
  return view && <Panel view={view} />;
}
