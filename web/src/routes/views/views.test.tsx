import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { type Answer, FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";
import { block, calendar, event } from "@/test/week";

type Kept = Schemas["KeptViewOut"];

// Wednesday 16/12/26, noon where the tests run
const NOW = new Date(2026, 11, 16, 12);
const at = (hour: number) => new Date(2026, 11, 16, hour).toISOString();
const ANY: Kept["filter"] = {
  space_id: null,
  project_id: null,
  label_id: null,
  owner: null,
  status: null,
  window_id: null,
  goal_id: null,
  due: null,
  planned: null,
};
const HOME = { id: "l1", name: "Home", state: "in_use", created_at: at(9) } as const;
const kept = (id: string, name: string, filter: Partial<Kept["filter"]>): Kept => ({
  id,
  name,
  kind: "list",
  filter: { ...ANY, ...filter },
  asked: null,
  created_at: at(9),
});

/** A server with views you keep, two tasks with a time today, and a meeting. */
function open(address: string, views: Kept[] = []) {
  const sent: [string, unknown][] = [];
  const done = (value: unknown) => Response.json({ change_set_id: "c1", summary: "Done", value });
  const change =
    (to: (id: string, body: unknown) => unknown): Answer =>
    (url, { method, body }) => {
      sent.push([`${method} ${url.pathname}`, body]);
      return done(to(url.pathname.split("/")[3] ?? "", body));
    };
  const blocks = [
    block("drawer", at(14), at(15), { item_id: "t1", title: "Fix the drawer" }),
    block("slides", at(16), at(17), { item_id: "t2", title: "Slides" }),
  ];
  const items = new FakeItems([
    item("t1", { title: "Fix the drawer", space_id: "home", labels: [HOME] }),
    item("t2", { title: "Slides" }),
  ]);
  serve(
    items.routes({
      "GET /api/labels": () => Response.json([HOME]),
      "GET /api/views": () => Response.json(views),
      "POST /api/views": change((_, body) => {
        views.push({ ...kept("new", "", {}), ...(body as Partial<Kept>) });
        return views.at(-1);
      }),
      "PATCH /api/views/*": change((id, body) =>
        Object.assign(views.find((view) => view.id === id) ?? {}, body),
      ),
      "DELETE /api/views/*": change((id) => {
        views.splice(
          views.findIndex((view) => view.id === id),
          1,
        );
        return null;
      }),
      "GET /api/calendar/events": () =>
        Response.json({
          events: [event("Standup", at(9), at(10))],
          blocks,
          calendars: [calendar("Work")],
        }),
    }),
  );
  return { sent, views, ...renderAt(address) };
}

const rows = () =>
  [...document.querySelectorAll(".p-row[data-row] .p-name")].map((name) => name.textContent);
const press = async (name: string | RegExp) => {
  fireEvent.click(await screen.findByRole("button", { name }));
};
/** The app's own view of everything, beside the list. */
const allTasks = () =>
  within(screen.getByRole("navigation", { name: "Views" })).getByRole("button", { name: /^All/ });
const choose = async (name: string) => {
  fireEvent.click(await screen.findByRole("menuitem", { name }));
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("keeps what is filtered as a view, then renames and deletes it", async () => {
  localStorage.setItem("jess-space", "home");
  const { sent, router } = open("/projects?space=all&label=l1");
  await press("Keep as a view");
  const name = screen.getByRole("textbox", { name: "Name of the view" });
  fireEvent.change(name, { target: { value: "Home stuff" } });
  fireEvent.submit(name);
  expect(await screen.findByRole("heading", { name: "Home stuff" })).toBeInTheDocument();
  expect(router.state.location.search).toEqual({ view: "new" });
  expect(sent[0]).toEqual([
    "POST /api/views",
    { name: "Home stuff", kind: "list", filter: { ...ANY, label_id: "l1" }, asked: null },
  ]);

  await press("Change the view Home stuff");
  await choose("Rename");
  const again = screen.getByRole("textbox", { name: "Name of the view" });
  fireEvent.change(again, { target: { value: "House" } });
  fireEvent.submit(again);
  expect(await screen.findByRole("heading", { name: "House" })).toBeInTheDocument();

  await press("Change the view House");
  await choose("Delete the view");
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: /^House/ })).toBeNull();
  });
  expect(router.state.location.search).not.toHaveProperty("view");
  expect(localStorage.getItem("jess-space")).toBe("home");
});

it("stays in every space when the last filter is taken off, whatever the device's", async () => {
  localStorage.setItem("jess-space", "home");
  open("/projects?space=all&label=l1");
  await press("Label: Home. Take this filter off");
  await waitFor(() => {
    expect(rows()).toEqual(["Fix the drawer", "Slides"]);
  });
  fireEvent.click(allTasks());
  expect(rows()).toEqual(["Fix the drawer", "Slides"]);
});

it("counts the app's views in the space they open in, not the kept view's", async () => {
  open("/projects?view=v1", [kept("v1", "Work only", { space_id: "work" })]);
  await waitFor(() => {
    expect(rows()).toEqual(["Slides"]);
  });
  const all = allTasks();
  expect(all).toHaveTextContent("All2");
  fireEvent.click(all);
  await waitFor(() => {
    expect(rows()).toEqual(["Fix the drawer", "Slides"]);
  });
});

it("follows a kept view changed on another device, without a reload", async () => {
  const { views } = open("/projects?view=v1", [kept("v1", "Mine", { label_id: "l1" })]);
  await waitFor(() => {
    expect(rows()).toEqual(["Fix the drawer"]);
  });
  views[0] = kept("v1", "Work only", { space_id: "work" });
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["kept_views"] });
  });
  expect(await screen.findByRole("heading", { name: "Work only" })).toBeInTheDocument();
  expect(rows()).toEqual(["Slides"]);
});

it("says what a view looks for is gone, and lets it be changed", async () => {
  const { sent } = open("/projects?view=v1", [kept("v1", "Old", { label_id: "merged" })]);
  expect(await screen.findByText(/The label this view looks for is gone/)).toBeInTheDocument();
  await press("Label: gone. Take this filter off");
  await press("Save in Old");
  await waitFor(() => {
    expect(sent).toEqual([["PATCH /api/views/v1", { filter: ANY }]]);
  });
  expect(screen.queryByText(/is gone/)).toBeNull();
});

it("finds the same in the week, where the rest is faded and the day's entries stay", async () => {
  open("/week?space=all&label=l1");
  const slides = await screen.findByRole("button", { name: /^Slides.*not in this view/ });
  expect(slides).toHaveAttribute("data-faded");
  expect(screen.getByRole("button", { name: /^Standup/ })).toHaveAttribute("data-faded");
  expect(screen.getByRole("button", { name: /^Fix the drawer/ })).not.toHaveAttribute("data-faded");
  const filters = screen.getByRole("group", { name: "Filters" });
  expect(within(filters).getByRole("button", { name: /^Label: Home/ })).toBeInTheDocument();
});
