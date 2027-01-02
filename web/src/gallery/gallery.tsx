import { type ReactNode, useLayoutEffect, useState } from "react";

import { Segmented } from "@/components/segmented";
import { Section } from "@/gallery/frame";
import { Moments } from "@/gallery/moments";
import { Approvals, Around, Buttons, Fields, Guides, Questions } from "@/gallery/parts-decide";
import { Finals, Frames, Lists, Reading, States } from "@/gallery/parts-other";
import { Writing } from "@/gallery/parts-writing";
import { YourDay } from "@/gallery/today";
import { Colors, Contrast, Type } from "@/gallery/tokens";
import { Windows } from "@/gallery/windows";

type Mode = "light" | "dark";
const root = document.documentElement;

/** The mode and reduced motion, set on the root element for this tab only, and put back when the gallery goes. */
function useSwitches() {
  const [mode, setMode] = useState<Mode>(root.dataset.mode === "dark" ? "dark" : "light");
  const [still, setStill] = useState(root.dataset.motion === "reduced");
  useLayoutEffect(() => {
    const before = root.dataset.mode;
    root.dataset.mode = mode;
    return () => {
      root.dataset.mode = before ?? "light";
    };
  }, [mode]);
  useLayoutEffect(() => {
    if (still) root.dataset.motion = "reduced";
    else delete root.dataset.motion;
    return () => {
      delete root.dataset.motion;
    };
  }, [still]);
  return { mode, setMode, still, setStill };
}

interface Switches {
  mode: Mode;
  setMode: (mode: Mode) => void;
  still: boolean;
  setStill: (still: boolean) => void;
  phone: boolean;
  setPhone: (phone: boolean) => void;
}

function Toolbar({ mode, setMode, still, setStill, phone, setPhone }: Switches) {
  return (
    <div className="top-0 sticky z-(--layer-sticky) border-b border-line bg-paper-raised">
      <div className="gap-x-5 py-2.5 mx-auto flex max-w-[1240px] flex-wrap items-center gap-y-2 px-6">
        <Segmented
          label="Mode"
          segments={[
            { id: "light", label: "Light" },
            { id: "dark", label: "Dark" },
          ]}
          value={mode}
          onChange={(id) => {
            setMode(id === "dark" ? "dark" : "light");
          }}
        />
        <Segmented
          label="Width"
          segments={[
            { id: "wide", label: "Desktop" },
            { id: "phone", label: "Phone" },
          ]}
          value={phone ? "phone" : "wide"}
          onChange={(id) => {
            setPhone(id === "phone");
          }}
        />
        <Segmented
          label="Motion"
          segments={[
            { id: "full", label: "Motion" },
            { id: "reduced", label: "Reduced motion" },
          ]}
          value={still ? "reduced" : "full"}
          onChange={(id) => {
            setStill(id === "reduced");
          }}
        />
      </div>
    </div>
  );
}

function Cards({ children }: { children: ReactNode }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(min(340px,100%),1fr))] items-start gap-4">
      {children}
    </div>
  );
}

function Components() {
  return (
    <>
      <Section
        title="Your day"
        lede="This one works: tick and untick, add something, drop it, finish the day."
      >
        <YourDay />
      </Section>
      <Section title="Pencil moments">
        <Moments />
      </Section>
      <Section
        title="Deciding"
        lede="Approvals have no pencil and no bounce, and a frame nothing else may use."
      >
        <Cards>
          <Questions />
          <Approvals />
          <Around />
        </Cards>
      </Section>
      <Section title="Controls">
        <Cards>
          <Buttons />
          <Fields />
          <Guides />
          <Finals />
        </Cards>
      </Section>
      <Section title="Writing">
        <Cards>
          <Writing />
        </Cards>
      </Section>
      <Section title="Frames">
        <div className="grid gap-6">
          <Frames />
        </div>
      </Section>
      <Section title="Lists and parts">
        <Cards>
          <Lists />
          <States />
        </Cards>
      </Section>
      <Section title="Reading" lede="Dense text, tables and the week don't move while you read.">
        <div className="grid gap-6">
          <Reading />
        </div>
        <Windows />
      </Section>
    </>
  );
}

/**
 * Every component and state, every pencil moment, the colors, type and measured contrast: the page used in reviews. In
 * development builds only (router.ts). All names and events are invented.
 */
export function GalleryPage() {
  const switches = useSwitches();
  const [phone, setPhone] = useState(false);
  const { mode } = switches;
  const width = phone
    ? "max-w-[375px] px-4 [--control:var(--control-touch)]"
    : "max-w-[1240px] px-6";
  return (
    <>
      <Toolbar {...switches} phone={phone} setPhone={setPhone} />
      <main className={`gallery gap-12 pb-24 mx-auto grid pt-8 ${width}`}>
        <header className="grid gap-2">
          <h1>Jess components</h1>
          <p className="max-w-[70ch] text-ink-muted">
            Every component, state and pencil moment. The rules are in docs/design/DESIGN.md. All
            names and events are invented.
          </p>
        </header>
        <Components />
        <Section title="Color">
          <Colors mode={mode} />
        </Section>
        <div className={phone ? "grid gap-6" : "grid grid-cols-2 items-start gap-6"}>
          <Section title="Type">
            <Type />
          </Section>
          <Contrast mode={mode} />
        </div>
      </main>
    </>
  );
}
