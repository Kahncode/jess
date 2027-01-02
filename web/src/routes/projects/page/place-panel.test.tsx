import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import type { Place } from "@/routes/projects/places";
import { renderAt } from "@/test/app";
import { FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

const GARAGE = {
  ref: "g1",
  name: "Garage Example",
  address: "Rue Haute 12",
  kind: "Car repair",
  meters_from_home: 1430,
};
const MARTA = { ref: "people/1", name: "Marta, Contoso", address: "3 Sample Road" };
const HOME: Place = {
  id: "p1",
  source: "home",
  name: null,
  address: "12 Example Street",
  untrusted: false,
};

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** The panel, opened from More, with what looking places up answers. */
async function open(
  maps: Schemas["PlacesFound"]["state"],
  place: Place | null = null,
  now: Schemas["PlaceNow"] | null = null,
) {
  const fake = new FakeItems([item("t1", { title: "Car inspection", place })]);
  const lookups = new Set<string | null>();
  const worded = (url: URL) => Boolean(url.searchParams.get("q"));
  serve(
    fake.routes({
      "GET /api/places": () => Response.json({ home: "12 Example Street", used: [] }),
      "GET /api/places/contacts": (url) =>
        Response.json({ found: worded(url) ? [MARTA] : [], unread: false }),
      "GET /api/places/found": (url) => {
        lookups.add(url.searchParams.get("lookup"));
        const found = maps === "worked" && worded(url) ? [GARAGE] : [];
        return Response.json({ state: maps, found });
      },
      "GET /api/places/p-new/now": () => Response.json(now),
    }),
  );
  const { router } = renderAt("/projects/t1");
  fireEvent.click(await screen.findByRole("button", { name: "More" }));
  const choice = place ? "Change the place" : "Choose a place";
  fireEvent.click(screen.getByRole("menuitem", { name: choice }));
  const form = await screen.findByRole("form", { name: "Where is it?" });
  const type = (value: string) => {
    fireEvent.change(within(form).getByLabelText("Place or address"), { target: { value } });
  };
  return { fake, form, type, router, lookups };
}

const put = (body: object) => ({ method: "PUT", path: "/api/items/t1/place", body });

it("sets a place Google Maps found, as one lookup, and undoes it", async () => {
  const now = { name: GARAGE.name, address: "Rue Haute 12, 1000 Exampleton" };
  const { fake, form, type, lookups } = await open("worked", null, now);
  expect(await within(form).findByText("Places from Google Maps.")).toBeInTheDocument();
  type("garage ex");
  const found = await within(form).findByRole("button", { name: /^Garage Example, Rue Haute 12/ });
  expect(found).toHaveTextContent("Car repair. 1.4 km from home");
  fireEvent.click(found);

  const said = "Where: Garage Example, Rue Haute 12, from Google Maps";
  expect(await screen.findByText(said)).toBeInTheDocument();
  expect(lookups.size).toBe(1);
  const [lookup] = lookups;
  // Your words go, never Google's
  expect(fake.sent).toEqual([put({ source: "google", ref: "g1", typed: "garage ex", lookup })]);
  const where = "Garage Example, Rue Haute 12, 1000 Exampleton Google Maps";
  await waitFor(() => {
    expect(screen.getByText("Where").nextSibling).toHaveTextContent(where);
  });

  fireEvent.click(screen.getByRole("button", { name: /Undo/ }));
  await screen.findByText("Undone");
  // The undo comes back on the live stream, as from any other tab
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["change_sets", "items"] });
  });
  await waitFor(() => {
    expect(screen.queryByText("Where")).toBeNull();
  });
});

it("shows your words alone while Google Maps can't say what the place is called", async () => {
  await open("no_answer", { ...HOME, id: "p-new", source: "google", address: "garage ex" });
  expect(screen.getByText("Where").nextSibling).toHaveTextContent(/^garage ex$/);
});

it("sets a contact's address, sending only the one picked", async () => {
  const { fake, form, type } = await open("worked");
  type("marta");
  const marta = await within(form).findByRole("button", { name: /^Marta, Contoso/ });
  expect(marta).toHaveTextContent("From your contacts");
  fireEvent.click(marta);

  await screen.findByText("Where: Marta, Contoso");
  expect(fake.sent).toEqual([put({ source: "contact", ...MARTA })]);
});

it.each([
  ["no_key", /To look places up, I need a Google Maps key\. Set it up/, "Set it up"],
  ["key_refused", /Google refuses my Maps key/, "Check the key"],
  ["no_answer", /Google Maps doesn't answer right now/, null],
] as const)("keeps the address as typed on %s, and says why", async (state, words, link) => {
  const { fake, form, type, router } = await open(state);
  expect(await within(form).findByRole("status")).toHaveTextContent(words);
  type(" Rue Haute 12 ");
  fireEvent.click(within(form).getByRole("button", { name: "Use this address" }));

  await screen.findByText("Where: Rue Haute 12");
  expect(fake.sent).toEqual([put({ source: "typed", address: "Rue Haute 12" })]);
  if (!link) return;
  fireEvent.click(await screen.findByRole("button", { name: "More" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Change the place" }));
  fireEvent.click(await screen.findByRole("button", { name: link }));
  await waitFor(() => {
    expect(router.state.location.href).toBe("/settings/connections?open=maps-key");
  });
});

it("shows home as the place now, and removes it", async () => {
  const { fake, form } = await open("worked", HOME);
  const home = await within(form).findByRole("button", { name: /^Home/ });
  expect(home).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(within(form).getByRole("button", { name: "Remove it" }));

  await screen.findByText("Removed the place");
  expect(fake.sent).toEqual([{ method: "PATCH", path: "/api/items/t1", body: { place_id: null } }]);
  await waitFor(() => {
    expect(screen.queryByText("Where")).toBeNull();
  });
});
