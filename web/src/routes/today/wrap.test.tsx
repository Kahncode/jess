import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { dayTask, dayView } from "@/test/day";
import { card, fakeJess } from "@/test/fake-jess";
import { lastRuns, part, routineRun, row } from "@/test/fake-runs";
import { DENTIST, inboxTests, tap } from "@/test/inbox";
import { item } from "@/test/items";

inboxTests();
beforeEach(() => {
  vi.setSystemTime(new Date(2026, 11, 17, 19));
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
});

const on = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();
const slipped = (id: string, title: string): Schemas["SlippedTask"] => ({
  item_id: id,
  title,
  was: { starts_at: on(17, 14), ends_at: on(17, 15) },
  now: { starts_at: on(18, 10), ends_at: on(18, 11) },
  change_set_id: `moved-${id}`,
  done: false,
  taken_by: [],
  put_off: 1,
  decision_id: null,
});
const link = (id: string) => ({ to: "item", id }) as const;

const MESSAGE = card(
  "tom",
  {
    template: "confirm",
    title: "Send this to Tom",
    line: "",
    yes_label: "Sent",
    no_label: "Leave it",
  },
  {
    kind: "messages.hand_off",
    beside: {
      kind: "message",
      message: {
        person: "Tom",
        to: [],
        cc: [],
        bcc: [],
        files: [],
        text: "Thanks for lunch.",
        link: "https://wa.example/tom",
      },
    } as unknown as NonNullable<Schemas["DecisionView"]["beside"]>,
  },
);

/** Jess on an evening: two tasks slipped, three were done, a question and a message wait. */
function jess() {
  const tasks = [slipped("bank", "Call the bank"), slipped("parcel", "Pick up the parcel")];
  const took: Record<string, string> = {};
  const left: unknown[] = [];
  const run = routineRun("wrap", new Date(2026, 11, 17, 18), [
    part("wrap.done", "Done", {
      rows: ["Outline", "Pricing", "Invoice"].map((name, i) =>
        row(name, { link: link(name), asks: i ? null : "took" }),
      ),
    }),
    part("wrap.began", "Started by me", {
      rows: [row("Renew the insurance", { note: "Started by me: compare offers", undo: "began" })],
    }),
    part("wrap.slipped", "Slipped", {
      rows: tasks.map((each) => row(each.title, { link: link(each.item_id) })),
    }),
    part("wrap.questions", "Questions", {
      rows: [row("Dentist", { link: { to: "decision", id: "dentist" } })],
    }),
    part("wrap.send_list", "For you to send", {
      rows: [row("Tom", { link: { to: "decision", id: "tom" } })],
    }),
    part("wrap.tomorrow", "Tomorrow", { rows: [row("Slides", { note: "First" })] }),
    part(null, "One good thing", { text: "You wrote **every** day." }),
  ]);
  const fake = fakeJess([DENTIST, MESSAGE], {
    ...lastRuns({ wrap: run }),
    "GET /api/days/*": (url) => {
      const day = url.pathname.split("/")[3] ?? "";
      const planned = day === "2026-12-18" ? [dayTask("block", on(18, 10), on(18, 11))] : [];
      return Response.json(
        dayView({ day, tasks: planned.map((task) => ({ ...task, item_id: "bank" })) }),
      );
    },
    "GET /api/plan/slipped/2026-12-17": () =>
      Response.json({
        day: "2026-12-17",
        refusal: null,
        tasks: tasks.map((task) =>
          fake.state.undone.includes(`moved-${task.item_id}`)
            ? { ...task, now: null, change_set_id: null }
            : task,
        ),
      }),
    "GET /api/items/*": (url) => {
      const id = url.pathname.split("/")[3] ?? "";
      return Response.json(item(id, { status: "done", took: (took[id] ?? null) as null }));
    },
    "POST /api/items/*/took": (url, { body }) => {
      took[url.pathname.split("/")[3] ?? ""] = (body as { took: string }).took;
      return Response.json({ change_set_id: "t", summary: "Noted", value: {} });
    },
    "POST /api/items/*/complete": (url) => {
      const id = url.pathname.split("/")[3];
      for (const task of tasks) if (task.item_id === id) task.done = true;
      return Response.json({ change_set_id: "d", summary: "Done", value: {} });
    },
    "GET /api/send-list": () =>
      Response.json({
        routine: null,
        messages: left.length ? [] : [row("Tom", { link: { to: "decision", id: "tom" } })],
      }),
    "POST /api/send-list/tom/leave": (_, { body }) => {
      left.push(body);
      return Response.json({ change_set_id: "s", summary: "Opened", value: null });
    },
  });
  return { ...fake, took, left };
}

const title = (name: string) => screen.findByRole("heading", { level: 1, name });

it("closes the day in the place of Today", async () => {
  const { took, left, state } = jess();
  const { queryClient } = renderAt("/today");
  await title("Three done, two slipped");
  expect(screen.queryByRole("region", { name: "Your day" })).toBeNull();
  expect(screen.getByRole("group", { name: /dentist/i })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "One good thing" })).toHaveTextContent(
    "You wrote every day.",
  );

  // Its new time is changed on its block in the Week
  const bank = within(await screen.findByRole("group", { name: "Call the bank" }));
  await waitFor(() => {
    expect(bank.getByRole("link", { name: /^Change/ })).toHaveAttribute(
      "href",
      "/week?day=2026-12-18&open=block",
    );
  });

  tap("Longer");
  await waitFor(() => {
    expect(took).toEqual({ Outline: "longer" });
  });

  const opened = vi.spyOn(window, "open").mockReturnValue(null);
  tap(/^Open in WhatsApp/);
  expect(opened).toHaveBeenCalledWith("https://wa.example/tom", "_blank", "noopener,noreferrer");
  await waitFor(() => {
    expect(left).toEqual([{ how: "opened" }]);
  });

  // What Jess began by itself, as you allowed its kind
  tap(/^Undo.*Renew the insurance/);
  await waitFor(() => {
    expect(state.undone).toEqual(["began"]);
  });
  tap("Undo both");
  await waitFor(() => {
    expect(state.undone).toEqual(["began", "moved-bank", "moved-parcel"]);
  });
  await queryClient.invalidateQueries({ queryKey: ["slipped"] });
  expect(await screen.findAllByText("No new time yet")).toHaveLength(2);
  expect(screen.queryByRole("button", { name: /^Undo both/ })).toBeNull();
});

it("moves a slipped task you did after all to what is done", async () => {
  jess();
  const { queryClient } = renderAt("/today");
  await title("Three done, two slipped");
  await screen.findByRole("group", { name: "Pick up the parcel" });
  tap("I did it: Pick up the parcel");
  await screen.findByRole("button", { name: "Undo" });
  await queryClient.invalidateQueries({ queryKey: ["slipped"] });
  await title("Four done, one slipped");
  const done = screen.getByRole("region", { name: "Done" });
  expect(within(done).getByText("Pick up the parcel")).toBeInTheDocument();
});

it("is there until the end of the day", async () => {
  jess();
  vi.setSystemTime(new Date(2026, 11, 18, 8));
  renderAt("/today");
  await screen.findByRole("region", { name: "Your day" });
  expect(screen.queryByText(/Your evening wrap/)).toBeNull();
});
