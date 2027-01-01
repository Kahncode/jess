// How the components answer a tap and draw: the rules of DESIGN.md's Motion. jsdom has no Web Animations, so each test
// records what would be animated; the tokens are loaded, so durations are the real ones.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import design from "../../design/tokens.json";
import { ApprovalCard } from "@/components/approval";
import { DecisionCard } from "@/components/decision";
import { type Item, ItemList } from "@/components/item";
import { EMAIL, DENTIST, LISBON } from "@/gallery/data";
import { toggle } from "@/gallery/state";

// The shared tokens, durations and easings among them, as tokens.css sets them (Vitest empties an imported stylesheet)
const tokens = `:root { ${Object.entries(design.shared)
  .map(([name, value]) => `--${name}: ${value};`)
  .join(" ")} }`;

interface Played {
  frames: Keyframe[];
  duration: number;
  cancelled: boolean;
}
let played: Played[] = [];

beforeEach(() => {
  const style = document.createElement("style");
  style.textContent = tokens;
  style.id = "tokens";
  document.head.append(style);
  played = [];
  vi.useFakeTimers();
  Element.prototype.animate = function (frames, options) {
    const entry = {
      frames: frames as Keyframe[],
      duration: Number((options as KeyframeAnimationOptions).duration ?? 0),
      cancelled: false,
    };
    played.push(entry);
    return {
      finished: Promise.resolve(),
      cancel: () => {
        entry.cancelled = true;
      },
    } as unknown as Animation;
  };
});

afterEach(() => {
  document.getElementById("tokens")?.remove();
  delete document.documentElement.dataset.motion;
  // @ts-expect-error jsdom has none: the stub goes
  delete Element.prototype.animate;
  vi.useRealTimers();
});

const ITEMS: Item[] = [
  { id: "a", time: "09:00", name: "Draft the outline", state: "open" },
  { id: "b", time: "11:00", name: "Review the page", state: "open" },
];

function Day() {
  const [items, setItems] = useState(ITEMS);
  return (
    <ItemList
      label="Day"
      items={items}
      nextUp
      onToggle={(id) => {
        setItems(toggle(items, id));
      }}
    />
  );
}

const check = (name: string) => screen.getByRole("button", { name: `Done: ${name}` });

describe("an item", () => {
  it("is done at once on a tap, and a tap on the next one isn't blocked by the drawing", () => {
    render(<Day />);
    fireEvent.click(check("Draft the outline"));
    expect(check("Draft the outline")).toHaveAttribute("aria-pressed", "true");
    expect(played.some((entry) => entry.duration > 0)).toBe(true); // still drawing
    fireEvent.click(check("Review the page"));
    expect(check("Review the page")).toHaveAttribute("aria-pressed", "true");
    expect(check("Review the page").closest(".item")).toHaveAttribute("data-state", "done");
  });

  it("appears finished with reduced motion: no duration, no graphite", () => {
    document.documentElement.dataset.motion = "reduced";
    const { container } = render(<Day />);
    fireEvent.click(check("Draft the outline"));
    expect(container.querySelector(".item .pencil.tick")).not.toBeNull();
    expect(played.filter((entry) => entry.duration > 0)).toEqual([]);
    expect(container.querySelector(".dust")).toBeNull();
  });

  it("cleans its marks up when it unmounts", () => {
    const { container, unmount } = render(<Day />);
    fireEvent.click(check("Draft the outline"));
    const marks = [...container.querySelectorAll(".pencil")];
    expect(marks.length).toBeGreaterThan(0);
    unmount();
    expect(played.every((entry) => entry.cancelled)).toBe(true);
    expect(marks.every((mark) => !mark.isConnected)).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe("a decision", () => {
  it("counts the first press at once, ignores presses during the beat, and blocks no other card", () => {
    const first = vi.fn();
    const second = vi.fn();
    render(
      <>
        <DecisionCard {...DENTIST} onAnswer={first} />
        <DecisionCard {...LISBON} onAnswer={second} />
      </>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Thursday/ }));
    expect(screen.getByRole("button", { name: /Thursday/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: /Tuesday/ }));
    fireEvent.click(screen.getByRole("button", { name: "Keep home time" }));
    expect(first.mock.calls).toEqual([["thu", false]]);
    expect(second.mock.calls).toEqual([["home", false]]);
  });
});

describe("an approval", () => {
  it("has no pencil and no bounce", async () => {
    const answered = vi.fn();
    const { container } = render(<ApprovalCard {...EMAIL} onAnswer={answered} />);
    fireEvent.click(screen.getByRole("button", { name: /^Send it/ }));
    await act(() => vi.runAllTimersAsync());
    expect(answered).toHaveBeenCalledWith("send", false);
    expect(container.querySelector(".pencil, .dust")).toBeNull();
    expect(
      played
        .flatMap((entry) => entry.frames)
        .filter((frame) => String(frame.transform).includes("scale")),
    ).toEqual([]);
  });
});
